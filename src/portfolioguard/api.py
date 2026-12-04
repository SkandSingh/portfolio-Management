"""Read-only API over a complete replay snapshot."""

import json
import os
from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware



def create_app(database: Path) -> FastAPI:
    app = FastAPI(title="PortfolioGuard AI", version="0.1.0")
    origins = os.getenv("PORTFOLIO_UI_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    app.add_middleware(CORSMiddleware, allow_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
                       allow_methods=["GET"])

    def query(sql, params=()):
        try:
            connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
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
    def get_run():
        return query("SELECT payload FROM run WHERE id=1")[0]["payload"]

    @app.get("/clients")
    def get_clients():
        return query("SELECT id, payload FROM clients ORDER BY id")

    @app.get("/clients/{client_id}")
    def get_client(client_id: str):
        rows = query("SELECT id, payload FROM clients WHERE id=?", (client_id,))
        if not rows:
            raise HTTPException(404, "Client not found")
        return rows[0]

    @app.get("/clients/{client_id}/history")
    def get_history(client_id: str):
        get_client(client_id)
        return query("SELECT day, nav, cash, baseline, positions, drift FROM daily WHERE client_id=? ORDER BY day",
                     (client_id,))

    @app.get("/clients/{client_id}/journal")
    def get_journal(client_id: str, status: str | None = None):
        get_client(client_id)
        return query("""SELECT signal_day, fill_day, status, payload FROM journal
                        WHERE client_id=? AND (? IS NULL OR status=?) ORDER BY signal_day DESC""",
                     (client_id, status, status))

    @app.get("/commentary")
    def get_commentary():
        return query("SELECT day, payload FROM commentary ORDER BY day DESC")

    return app


app = create_app(Path(os.getenv("PORTFOLIO_DB", "results/replay.sqlite")))
