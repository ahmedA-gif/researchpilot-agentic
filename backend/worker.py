"""At-least-once DB queue with leases, heartbeats, fencing, and checkpoint recovery."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from sqlalchemy import or_, select, update

from .db import Run, Session, emit, init_db
from .models import BudgetExceeded, ProviderUnavailable
from .workflow import EvidenceInsufficient, LeaseLost, execute_run, preserve_partial_report

log = logging.getLogger(__name__)
LEASE_SECONDS = 120


@dataclass
class Lease:
    run_id: str
    until: float
    lock: threading.Lock = field(default_factory=threading.Lock)
    lost: bool = False

    def check(self):
        with self.lock, Session() as db:
            run = db.get(Run, self.run_id)
            if self.lost or not run or run.status != 'running' or run.lease_until != self.until:
                self.lost = True
                raise LeaseLost('Run ownership changed.')

    def heartbeat(self):
        with self.lock, Session.begin() as db:
            until = time.time() + LEASE_SECONDS
            result = db.execute(update(Run).where(Run.id == self.run_id, Run.status == 'running', Run.lease_until == self.until).values(lease_until=until))
            if result.rowcount:
                self.until = until
            else:
                self.lost = True


def claim_next(account_id=None) -> Lease | None:
    now = time.time()
    with Session.begin() as db:
        condition = or_(Run.status == 'queued', (Run.status == 'running') & (Run.lease_until < now))
        if account_id:
            from .accounts import Ownership
            condition = condition & Run.project_id.in_(select(Ownership.project_id).where(Ownership.account_id==account_id))
        query = select(Run).where(condition).order_by(Run.created).limit(1)
        if db.bind.dialect.name == 'postgresql':
            query = query.with_for_update(skip_locked=True)
        run = db.scalar(query)
        if run and run.stage in {'embedding','interactive'}:
            run.status = 'failed'
            run.error = 'Interrupted interactive request. Submit it again.'
            run.completed = now
            return None
        if not run:
            return None
        until = now + LEASE_SECONDS
        result = db.execute(update(Run).where(Run.id == run.id, condition).values(status='running', lease_until=until, started=run.started or now, error=''))
        if not result.rowcount:
            return None
        emit(db, run.id, 'running', 'Worker acquired investigation lease')
        return Lease(run.id, until)


def finish(lease: Lease, status: str, error: str = ''):
    with lease.lock, Session.begin() as db:
        result = db.execute(update(Run).where(Run.id == lease.run_id, Run.status == 'running', Run.lease_until == lease.until).values(status=status, error=error, completed=time.time(), lease_until=0.0))
        if result.rowcount:
            emit(db, lease.run_id, status, error or 'Investigation artifacts are ready for researcher review')


def process(lease: Lease):
    stop = threading.Event()

    def heartbeats():
        while not stop.wait(20):
            try:
                lease.heartbeat()
                if lease.lost:
                    return
            except Exception:
                log.warning('Heartbeat failed for run %s; ownership will be checked before writes', lease.run_id)

    heartbeat = threading.Thread(target=heartbeats, daemon=True, name=f'heartbeat-{lease.run_id[:8]}')
    heartbeat.start()
    try:
        execute_run(lease.run_id, fence=lease.check)
        finish(lease, 'needs_review')
    except LeaseLost:
        pass  # Another worker or user now owns the state. Never overwrite it.
    except (BudgetExceeded, EvidenceInsufficient) as exc:
        try:
            lease.check()
            preserve_partial_report(lease.run_id, str(exc))
        except (LeaseLost, BudgetExceeded):
            pass
        finish(lease, 'needs_review', str(exc))
    except ProviderUnavailable as exc:
        finish(lease, 'failed', str(exc))
    except Exception as exc:
        # Provider response bodies can contain source text or credentials. Persist only the type.
        finish(lease, 'failed', f'Investigation stopped: {type(exc).__name__}. Check provider availability and resume.')
        log.warning('Run %s stopped (%s)', lease.run_id, type(exc).__name__)
    finally:
        stop.set()
        heartbeat.join(timeout=2)


class WorkerHandle:
    def __init__(self):
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True, name='researchpilot-worker')
        self.thread.start()
        self.monitor = threading.Thread(target=self.monitor_loop, daemon=True, name='literature-monitor')
        self.monitor.start()

    def monitor_loop(self):
        from .intelligence import poll_monitors
        while not self.stopping.is_set():
            try:
                poll_monitors()
            except Exception as exc:
                log.warning('Literature monitor stopped this cycle (%s)', type(exc).__name__)
            self.stopping.wait(60)

    def loop(self):
        while not self.stopping.is_set():
            try:
                lease = claim_next()
                if lease:
                    process(lease)
                    continue
            except Exception as exc:
                log.warning('Queue polling failed (%s)', type(exc).__name__)
            self.stopping.wait(1)

    def stop(self):
        self.stopping.set()
        self.thread.join(timeout=3)
        self.monitor.join(timeout=3)


def start_worker() -> WorkerHandle:
    return WorkerHandle()


def stop_worker(handle: WorkerHandle | None):
    if handle:
        handle.stop()


def main():
    init_db()
    handle = start_worker()
    try:
        while handle.thread.is_alive():
            handle.thread.join(timeout=1)
    except KeyboardInterrupt:
        handle.stop()


if __name__ == '__main__':
    main()
