"""Local client drafts, validated uploads, and replay jobs."""

from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import re
import sqlite3
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .agents import Terms
from .core import Client
from .event_replay import event_replay
from .scenarios import load_market, parse_mandate, scenario
from .synthetic import WARMUP


class ClientDraft(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9-]{1,24}$")
    name: str = Field(min_length=1, max_length=80)
    initial_cash_cents: int = Field(gt=0, le=10**12)
    allowed: list[str]
    asset_cap_bp: int = Field(ge=0, le=10_000)
    equity_cap_bp: int = Field(ge=0, le=10_000)
    min_cash_bp: int = Field(ge=0, le=10_000)


class RunRequest(BaseModel):
    market_id: UUID | None = None
    seed: int = Field(default=42, ge=0, le=2**32 - 1)


class Studio:
    def __init__(self, root: Path):
        self.root = root

    def connect(self):
        self.root.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.root / "studio.sqlite")
        with db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS draft (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS job (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, completed INTEGER NOT NULL,
                    total INTEGER NOT NULL, error TEXT
                );
            """)
        return closing(db)

    def drafts(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM draft ORDER BY id")]

    def path(self, run_id: UUID) -> Path:
        return self.root / f"{run_id}.sqlite"

    def market(self, market_id: UUID) -> Path:
        return self.root / f"{market_id}.csv"

    def write_progress(self, run_id, done, total, status="running", error=None):
        with self.connect() as db, db:
            db.execute("UPDATE job SET status=?, completed=?, total=?, error=? WHERE id=?",
                       (status, done, total, error, str(run_id)))

    def run(self, run_id, inputs, seed, total):
        try:
            event_replay(self.path(run_id), inputs, seed, Terms(),
                         progress=lambda done, size: self.write_progress(run_id, done, size)
                         if done == size or done % 10 == 0 else None)
            self.write_progress(run_id, total, total, "complete")
        except (ValueError, OSError, sqlite3.Error):
            self.write_progress(run_id, 0, total, "failed", "Replay failed. Check your inputs and try again.")
        except Exception:
            self.write_progress(run_id, 0, total, "failed", "Replay stopped unexpectedly.")
            raise


def register_studio(app: FastAPI, studio: Studio):
    @app.get("/studio/clients")
    def list_drafts():
        return studio.drafts()

    @app.post("/studio/clients", status_code=201)
    def add_client(draft: ClientDraft):
        data = draft.model_dump()
        if re.fullmatch(r"PG-\d{2}", draft.id, re.IGNORECASE) or not draft.name.strip() or not draft.allowed:
            raise HTTPException(422, "Choose a unique ID, a name and at least one allowed asset.")
        try:
            parse_mandate(data)
            with studio.connect() as db, db:
                if db.execute("SELECT COUNT(*) FROM draft").fetchone()[0] >= 150:
                    raise HTTPException(409, "This workspace supports up to 150 added clients.")
                db.execute("INSERT INTO draft VALUES (?, ?)", (draft.id, json.dumps(data)))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "That client ID already exists.") from error
        return data

    @app.post("/studio/market", status_code=201)
    async def upload_market(request: Request):
        if request.headers.get("content-type", "").split(";")[0] != "text/csv":
            raise HTTPException(415, "Upload the data as a CSV file.")
        data = bytearray()
        async for block in request.stream():
            if len(data) + len(block) > 2 * 1024 * 1024:
                raise HTTPException(413, "Choose a CSV smaller than 2 MB.")
            data.extend(block)
        uid = uuid4()
        path = studio.market(uid)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_bytes(bytes(data))
            sessions = load_market(path)
        except (ValueError, KeyError, TypeError) as error:
            path.unlink(missing_ok=True)
            raise HTTPException(422, f"Invalid market CSV. {error}") from error
        return {"id": uid, "start": sessions[0].market.day, "end": sessions[-1].market.day,
                "sessions": len(sessions) - WARMUP,
                "stale_marks": sum(len(session.stale) for session in sessions)}

    @app.post("/studio/runs", status_code=202)
    def start_run(data: RunRequest, tasks: BackgroundTasks):
        path = studio.market(data.market_id) if data.market_id else None
        if path and not path.is_file():
            raise HTTPException(404, "Upload the historical CSV first.")
        try:
            inputs = scenario(data.seed, market_file=path)
            clients = list(inputs.clients)
            mandates = inputs.initial.copy()
            for raw in studio.drafts():
                mandate = parse_mandate(raw)
                key = raw["id"]
                clients.append(Client(key, raw["initial_cash_cents"], mandate.policy, raw["name"]))
                mandates[key] = mandate
            inputs = replace(inputs, clients=tuple(clients), initial=mandates)
        except (ValueError, KeyError) as error:
            raise HTTPException(422, str(error)) from error
        run_id = uuid4()
        size = len(inputs.sessions) - WARMUP
        with studio.connect() as db, db:
            db.execute("INSERT INTO job VALUES (?, 'queued', 0, ?, NULL)", (str(run_id), size))
        tasks.add_task(studio.run, run_id, inputs, data.seed, size)
        return {"id": run_id, "total": size}

    @app.get("/studio/runs/{run_id}")
    def run_status(run_id: UUID):
        with studio.connect() as db:
            row = db.execute("SELECT status,completed,total,error FROM job WHERE id=?", (str(run_id),)).fetchone()
        if not row:
            raise HTTPException(404, "Replay not found.")
        return dict(zip(("status", "completed", "total", "error"), row, strict=True))
