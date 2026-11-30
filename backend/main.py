from contextlib import asynccontextmanager
from datetime import datetime
import json
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .conversation import MUTATIONS, process_turn
from .event import IST
from .intent import classify
from .store import Store

ROOT = Path(__file__).resolve().parent.parent


class Turn(BaseModel):
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{12,80}$")
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{12,80}$")
    text: str = Field(min_length=1, max_length=500)
    language: Literal["en", "hi", "hinglish"] = "hinglish"
    replace: bool = False
    diagnostics: bool = False
    confirmation_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Enter a command first.")
        return value.strip()


def save_draft(db, turn, draft):
    if draft is None:
        db.execute("DELETE FROM conversations WHERE session_id = ?", (turn.session_id,))
    else:
        db.execute("""
            INSERT INTO conversations (session_id, draft) VALUES (?, ?)
            ON CONFLICT(session_id) DO UPDATE SET draft = excluded.draft
        """, (turn.session_id, json.dumps(draft, ensure_ascii=False)))


def create_app(db_path=None, clock=None, static_directory=None):
    store = Store(db_path or os.environ.get("EVENTSAATHI_DB", ROOT / "data" / "eventsaathi.sqlite3"))
    get_time = clock or (lambda: datetime.now(IST))

    def current_time():
        return get_time().astimezone(IST)

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize(current_time())
        yield

    app = FastAPI(title="EventSaathi", version="1.0.0", lifespan=lifespan)

    @app.get("/api/health")
    def health():
        with store.connect() as db:
            db.execute("SELECT 1 FROM metadata").fetchone()
        return {"status": "ok"}

    @app.get("/api/dashboard")
    def dashboard():
        return store.dashboard()

    @app.post("/api/conversation")
    def conversation(turn: Turn):
        with store.connect(write=True) as db:
            receipt = db.execute("SELECT response FROM receipts WHERE session_id = ? AND request_id = ?",
                                 (turn.session_id, turn.request_id)).fetchone()
            if receipt:
                response = json.loads(receipt[0])
            else:
                row = db.execute("SELECT draft FROM conversations WHERE session_id = ?", (turn.session_id,)).fetchone()
                instruction = classify(turn.text)
                response = process_turn(db, turn, current_time(), json.loads(row[0]) if row else None, instruction)
                response["intent"] = instruction.intent.value
                save_draft(db, turn, response["draft"])
                db.execute("INSERT INTO receipts VALUES (?, ?, ?)",
                           (turn.session_id, turn.request_id, json.dumps(response, ensure_ascii=False)))
            if turn.diagnostics:
                response["diagnostics"] = {"received_text": turn.text, "language": turn.language}
            if response["kind"] in MUTATIONS:
                response["dashboard"] = store.read_dashboard(db)
        return response

    dist = Path(static_directory or ROOT / "dist")
    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def home():
            return FileResponse(dist / "index.html")

    return app


app = create_app()
