"""Bounded, authenticated Vercel worker invocations."""

import os
import secrets
from fastapi import HTTPException, Request


def register(app):
    from .worker import claim_next, process
    from .intelligence import poll_monitors

    @app.post("/api/v1/hosted-worker")
    def work():
        from .accounts import identity

        lease = claim_next(identity.get())
        if lease:
            process(lease)
        return {"claimed": bool(lease)}

    @app.get("/internal/scheduled")
    def scheduled(request: Request):
        secret = os.getenv("CRON_SECRET")
        if not secret or not secrets.compare_digest(request.headers.get("authorization", ""), "Bearer " + secret):
            raise HTTPException(403, "Scheduler access required.")
        poll_monitors()
        return work()
