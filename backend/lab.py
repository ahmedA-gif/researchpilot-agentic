"""Approval-bound experiments and reproducible agent-based simulations."""

import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, field_validator
from sqlalchemy import select

from .contracts import Contract
from .db import Record, record
from .workflow import corpus_fingerprint, latest_constraints


class Trial(Contract):
    passport: str
    values: list[float] = Field(min_length=12, max_length=10000)
    windows: list[int] = Field(min_length=1, max_length=10)
    hourly_rate: float = Field(default=0, ge=0, le=10000, allow_inf_nan=False)

    @field_validator("values")
    @classmethod
    def finite(cls, values):
        if any(not -1e12 <= value <= 1e12 for value in values):
            raise ValueError("Use finite observations in the supported range.")
        return values


def current_passport(db, pid, key):
    passport = db.get(Record, key)
    if not passport or passport.kind != "experiment" or passport.project_id != pid:
        raise HTTPException(404, "Select an experiment passport in this project.")
    body = passport.body
    decision = db.scalar(
        select(Record)
        .where(
            Record.project_id == pid,
            Record.kind == "decision",
            Record.body["artifact_id"].as_string() == body.get("gap_id"),
        )
        .order_by(Record.created.desc(), Record.id.desc())
        .limit(1)
    )
    constraints = latest_constraints(db, pid)
    revised = db.scalar(select(Record.id).where(Record.project_id == pid, Record.supersedes == body.get("gap_id")))
    if (
        not decision
        or decision.id != body.get("approval_id")
        or decision.body.get("action") != "approve"
        or revised
        or body.get("corpus_fingerprint") != corpus_fingerprint(db, pid)
        or body.get("constraints_revision_id") != (constraints.id if constraints else None)
    ):
        raise HTTPException(409, "This passport needs a current approval and evidence snapshot.")
    return passport


RUNNER = Path(__file__).with_name("experiment_runner.py")


def prepare(db, pid, trial):
    current_passport(db, pid, trial.passport)
    if min(trial.windows) < 2 or max(trial.windows) > min(100, len(trial.values) - 5):
        raise HTTPException(422, "Use windows of 2–100 and leave at least five test observations.")
    body = trial.model_dump()
    body["windows"] = sorted(set(trial.windows))
    body["runner_sha256"] = hashlib.sha256(RUNNER.read_bytes()).hexdigest()
    body["sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return record(db, pid, "trial", body)


def execute(db, pid, plan, approval):
    if not plan or plan.project_id != pid or plan.kind != "trial" or approval != plan.body["sha256"]:
        raise HTTPException(409, "Confirm the exact saved dataset and configuration.")
    prior = db.scalar(
        select(Record).where(Record.project_id == pid, Record.kind == "result", Record.supersedes == plan.id)
    )
    if prior:
        return prior
    body = plan.body
    current_passport(db, pid, body["passport"])
    if hashlib.sha256(RUNNER.read_bytes()).hexdigest() != body["runner_sha256"]:
        raise HTTPException(409, "Runner changed. Prepare a new configuration.")
    decision = record(db, pid, "execution_approval", {"trial": plan.id, "digest": approval, "actor": "owner"})
    started = time.monotonic()
    with TemporaryDirectory() as directory:
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(RUNNER)],
                input=json.dumps(body),
                cwd=directory,
                env={},
                text=True,
                timeout=6,
                check=True,
                capture_output=True,
            )
        except (subprocess.SubprocessError, OSError):
            raise HTTPException(503, "The bounded experiment could not finish.") from None
    seconds = time.monotonic() - started
    return record(
        db,
        pid,
        "result",
        json.loads(result.stdout)
        | {
            "trial": plan.id,
            "approval": decision.id,
            "seconds": seconds,
            "gpu_hours": 0,
            "estimated_cost": seconds * body["hourly_rate"] / 3600,
            "method": "Rolling mean vs previous observation, identical chronological test window",
        },
        supersedes=plan.id,
    )


class Simulation(Contract):
    observed: list[Literal[0, 1]] = Field(default_factory=list, max_length=10000)
    agents: int = Field(default=12, ge=2, le=100)
    rounds: int = Field(default=10, ge=1, le=50)
    seed: int = Field(default=42, ge=0, le=100000)
    accuracy: float = Field(default=0.7, ge=0, le=1)
    influence: float = Field(default=0.3, ge=0, le=1)


def simulate(config):
    """Synthetic binary evidence and synchronous peer updates under a fixed seed."""

    def scenario(influence, seed):
        rng = random.Random(seed)
        votes = [int(rng.random() < config.accuracy) for _ in range(config.agents)]
        history = [statistics.fmean(votes)]
        for _ in range(config.rounds):
            updated = []
            for i, vote in enumerate(votes):
                peer = (i + rng.randrange(1, config.agents)) % config.agents
                updated.append(votes[peer] if rng.random() < influence else vote)
            votes = updated
            history.append(statistics.fmean(votes))
            if len(set(votes)) == 1:
                break
        return history

    history = scenario(config.influence, config.seed)
    sensitivity = []
    for influence in sorted({0, config.influence, 0.5, 1}):
        outcomes = [scenario(influence, config.seed + offset)[-1] for offset in range(50)]
        sensitivity.append(
            {
                "influence": influence,
                "mean_accuracy": statistics.fmean(outcomes),
                "false_consensus": outcomes.count(0) / len(outcomes),
            }
        )
    # Compare predicted initial accuracy to held-out binary outcomes when provided.
    calibration = None
    if config.observed:
        actual = statistics.fmean(config.observed)
        calibration = {
            "size": len(config.observed),
            "observed": actual,
            "gap": config.accuracy - actual,
            "brier": statistics.fmean((config.accuracy - v) ** 2 for v in config.observed),
        }
    return {
        "calibration": calibration,
        "history": history,
        "sensitivity": sensitivity,
        "config": config.model_dump(),
        "termination": "consensus" if history[-1] in (0, 1) else "round limit",
    }
