"""Local replay setup, quotes, and read-only views of published snapshots."""

import json
import os
from pathlib import Path
from uuid import UUID
import sqlite3

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .studio import Studio, register_studio
from .live import live_from_environment



def create_app(database: Path, studio_root: Path | None = None) -> FastAPI:
    app = FastAPI(title="PortfolioGuard AI", version="0.1.0")
    origins = os.getenv("PORTFOLIO_UI_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    app.add_middleware(CORSMiddleware, allow_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    studio = Studio(studio_root or database.parent / "studio")
    register_studio(app, studio)
    live_market = live_from_environment()

    @app.get("/market/quotes")
    def quotes():
        return live_market.response()

    def query(sql, params=(), run_id: UUID | None = None):
        snapshot = studio.path(run_id) if run_id else database
        try:
            connection = sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)
        except sqlite3.OperationalError as error:
            raise HTTPException(503, "Run the offline replay to publish a snapshot") from error
        try:
            connection.row_factory = sqlite3.Row
            rows = [dict(row) for row in connection.execute(sql, params)]
        finally:
            connection.close()
        for row in rows:
            for field in ("payload", "positions", "drift"):
                if field in row:
                    row[field] = json.loads(row[field])
        return rows

    @app.get("/run")
    def get_run(run_id: UUID | None = None):
        return query("SELECT payload FROM run WHERE id=1", run_id=run_id)[0]["payload"]

    @app.get("/clients")
    def get_clients(run_id: UUID | None = None):
        return query("SELECT id, payload FROM clients ORDER BY id", run_id=run_id)

    @app.get("/clients/{client_id}")
    def get_client(client_id: str, run_id: UUID | None = None):
        rows = query("SELECT id, payload FROM clients WHERE id=?", (client_id,), run_id)
        if not rows:
            raise HTTPException(404, "Client not found")
        return rows[0]

    @app.get("/clients/{client_id}/history")
    def get_history(client_id: str, run_id: UUID | None = None):
        get_client(client_id, run_id)
        return query("SELECT day, nav, cash, baseline, positions, drift FROM daily WHERE client_id=? ORDER BY day",
                     (client_id,), run_id)

    @app.get("/clients/{client_id}/journal")
    def get_journal(client_id: str, status: str | None = None, run_id: UUID | None = None):
        get_client(client_id, run_id)
        return query("""SELECT signal_day, fill_day, status, payload FROM journal
                        WHERE client_id=? AND (? IS NULL OR status=?) ORDER BY signal_day DESC""",
                     (client_id, status, status), run_id)

    @app.get("/commentary")
    def get_commentary(run_id: UUID | None = None):
        return query("SELECT day, payload FROM commentary ORDER BY day DESC", run_id=run_id)

    return app


app = create_app(Path(os.getenv("PORTFOLIO_DB", "results/replay.sqlite")))
