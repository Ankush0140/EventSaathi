"""Authenticated dashboard and conversation endpoints, including Round 2 URL aliases."""

import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .auth import digest, event_access
from .conversation import MUTATIONS, VoiceContext, process_turn
from .event import LEGACY_EVENT_ID
from .event_voice import handle_event_reference
from .intent import classify

DRAFT_TTL = 15 * 60
RECEIPT_TTL = 8 * 60 * 60
SCOPE_SQL = "event_id = ? AND user_id = ? AND auth_session = ? AND conversation_id = ?"


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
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


def scoped_dashboard(store, db, access):
    return store.read_dashboard(db, access.event_id,
                                team_id=None if access.manager else access.team_id,
                                user_id=None if access.manager else access.user_id)


def save_draft(db, scope, context, draft, instant):
    if draft is None:
        db.execute(f"DELETE FROM scoped_conversations WHERE {SCOPE_SQL}", scope)
    else:
        db.execute("""
            INSERT INTO scoped_conversations
                (event_id, user_id, auth_session, conversation_id, context, draft, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(event_id, user_id, auth_session, conversation_id) DO UPDATE SET
                draft = excluded.draft, context = excluded.context, expires_at = excluded.expires_at
        """, (*scope, context, json.dumps(draft, ensure_ascii=False), instant + DRAFT_TTL))


def voice_routes(store, auth, clock):
    router = APIRouter(prefix="/api")

    @router.get("/dashboard")
    def legacy_dashboard(request: Request):
        return dashboard(request, LEGACY_EVENT_ID)

    @router.get("/events/{event_id}/dashboard")
    def dashboard(request: Request, event_id: int):
        with store.connect() as db:
            db.execute("BEGIN")
            user, _ = auth.identify(db, request, clock())
            return scoped_dashboard(store, db, event_access(db, event_id, user["id"]))

    @router.post("/conversation")
    def legacy_conversation(turn: Turn, request: Request):
        return conversation(turn, request, LEGACY_EVENT_ID)

    @router.post("/events/{event_id}/conversation")
    def conversation(turn: Turn, request: Request, event_id: int):
        now = clock()
        instant = int(now.timestamp())
        with store.connect(write=True) as db:
            user, session_hash = auth.identify(db, request, now, write=True)
            access = event_access(db, event_id, user["id"])
            selected = db.execute("SELECT event_id FROM selected_events WHERE auth_session=?", (session_hash,)).fetchone()
            if selected and selected["event_id"] != event_id:
                raise HTTPException(409, "The selected event changed. Open the event again before sending a command.")
            special = handle_event_reference(db, store, turn, user, session_hash, now)
            if special is not None:
                if turn.diagnostics:
                    special["diagnostics"] = {"received_text": turn.text, "language": turn.language}
                return special
            scope = (event_id, user["id"], session_hash, turn.session_id)
            db.execute("DELETE FROM scoped_conversations WHERE expires_at <= ?", (instant,))
            db.execute("DELETE FROM scoped_receipts WHERE expires_at <= ?", (instant,))
            request_hash = digest(turn.model_dump_json())
            receipt = db.execute(f"""
                SELECT request_hash, response, context FROM scoped_receipts WHERE {SCOPE_SQL} AND request_id = ?
            """, (*scope, turn.request_id)).fetchone()
            if receipt:
                if receipt["request_hash"] != request_hash or receipt["context"] != access.context:
                    raise HTTPException(409, "This request must be retried with a new request ID.")
                response = json.loads(receipt["response"])
            else:
                row = db.execute(f"SELECT draft, context FROM scoped_conversations WHERE {SCOPE_SQL}", scope).fetchone()
                draft = json.loads(row["draft"]) if row and row["context"] == access.context else None
                teams = store.team_catalog(db, event_id)
                instruction = classify(turn.text, teams.values())
                context = VoiceContext(turn.language, turn.text, turn.replace, turn.confirmation_id, access, teams)
                response = process_turn(db, context, now, draft, instruction)
                response["intent"] = instruction.intent.value
                save_draft(db, scope, access.context, response["draft"], instant)
                db.execute("""
                    INSERT INTO scoped_receipts
                        (event_id, user_id, auth_session, conversation_id, request_id, context, request_hash, response, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (*scope, turn.request_id, access.context, request_hash,
                      json.dumps(response, ensure_ascii=False), instant + RECEIPT_TTL))
            if turn.diagnostics:
                response["diagnostics"] = {"received_text": turn.text, "language": turn.language}
            if response["kind"] in MUTATIONS:
                response["dashboard"] = scoped_dashboard(store, db, access)
        return response

    return router
