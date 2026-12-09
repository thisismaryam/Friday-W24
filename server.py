"""FRIDAY's server, with its four signals, redacted storage, retention, alert checker and dashboard built in.

    python -m pip install -r requirements.txt
    python -m uvicorn server:app --port 8000

    POST /ask            {"question": "...", "user": "optional"}   -> an answer; one metrics row is written
    GET  /dashboard      the live dashboard (one HTML page)
    GET  /api/summary    the same numbers as JSON
    GET  /health         {"ok": true}

Written from week 23's server.py (a FastAPI app with /health) and week 22's make_app(answer_fn) shape: create_app()
takes the settings and the models as arguments, so the tests run it with a pretend model and the network off.
By default it answers with the pretend model (FRIDAY_BACKEND=fake); set FRIDAY_BACKEND=live and the keys in .env for the real one.
"""
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from friday import dashboard, signals
from friday.monitor import run_check
from friday.retention import run_retention
from friday.scheduler import Scheduler
from friday.service import Friday
from friday.settings import Settings


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    user: Optional[str] = Field(default=None, max_length=200)   # only used to scramble the id; never stored


def create_app(settings=None, models=None, run_scheduler=True, clock=time.time):
    settings = settings or Settings.from_env()
    friday = Friday(settings, models=models, clock=clock)
    scheduler = Scheduler()
    # The scheduled jobs: the alert checker every few minutes and the 30-day cleanup once a day (and once at start).
    scheduler.add("alert-check", settings.check_every_s, lambda: run_check(settings, now=clock()), run_now=False)
    scheduler.add("retention", settings.retention_every_s, lambda: run_retention(settings, friday.store, now=clock()))

    @asynccontextmanager
    async def lifespan(app):
        if run_scheduler:
            scheduler.start()
        yield
        scheduler.stop()

    app = FastAPI(title="FRIDAY", lifespan=lifespan)
    app.state.friday, app.state.scheduler, app.state.settings = friday, scheduler, settings

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/ask")
    def ask(body: AskRequest):
        result = friday.ask(body.question, body.user or "")
        if result["status"] == "giveup":
            return JSONResponse(status_code=504, content={"error": "FRIDAY took too long", **result})
        if result["status"] == "error":
            return JSONResponse(status_code=502, content={"error": "FRIDAY could not answer", **result})
        return result

    @app.get("/api/summary")
    def api_summary():
        return signals.summarize(friday.store.read(), clock(), settings)

    @app.get("/dashboard", response_class=HTMLResponse)
    def dash():
        return dashboard.build(settings, now=clock())

    return app


app = create_app()
