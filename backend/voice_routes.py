"""Authenticated dashboard and conversation endpoints, including Round 2 URL aliases."""

import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .auth import digest, event_access
from .conversation import MUTATIONS, QUERIES, VoiceContext, process_turn
from .event import LEGACY_EVENT_ID
from .event_management import LEGACY_WORKSPACE, WORKSPACE_PATTERN
from .event_voice import event_reference, handle_event_reference
from .intent import INTELLIGENCE_QUERIES, classify
from .readiness import calculate_readiness
from .replies import read_query, reply

DRAFT_TTL = 15 * 60
RECEIPT_TTL = 8 * 60 * 60
SCOPE_SQL = "event_id = ? AND user_id = ? AND auth_session = ? AND conversation_id = ?"


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{12,80}$")
    workspace_id: str = Field(default=LEGACY_WORKSPACE, pattern=WORKSPACE_PATTERN)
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


def scoped_dashboard(store, db, access, now):
    team_id = None if access.manager else access.team_id
    data = store.read_dashboard(db, access.event_id, team_id=team_id,
                                user_id=None if access.manager else access.user_id, viewer_id=access.user_id)
    data["readiness"] = calculate_readiness(data["tasks"], data["issues"], team_id=team_id, now=now)
    return data


def save_draft(db, scope, context, draft, instant, workspace):
    if draft is None:
        db.execute(f"DELETE FROM scoped_conversations WHERE {SCOPE_SQL}", scope)
    else:
        db.execute("""
            INSERT INTO scoped_conversations
                (event_id, user_id, auth_session, conversation_id, context, draft, expires_at, workspace_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(event_id, user_id, auth_session, conversation_id) DO UPDATE SET
                draft = excluded.draft, context = excluded.context, expires_at = excluded.expires_at
        """, (*scope, context, json.dumps(draft, ensure_ascii=False), instant + DRAFT_TTL, workspace))


def workspace_scope(db, auth, request, now, event_id, turn, *, require_selected=False):
    user, session = auth.identify(db, request, now, write=True)
    access = event_access(db, event_id, user["id"])
    selected = db.execute("SELECT event_id FROM selected_events WHERE auth_session=? AND workspace_id=?",
                          (session,turn.workspace_id)).fetchone()
    if selected and selected["event_id"] != event_id:
        raise HTTPException(409, "The selected event changed. Open the event again before sending a command.")
    if selected is None and (require_selected or turn.workspace_id != LEGACY_WORKSPACE):
        raise HTTPException(409, "Open this event in this workspace before sending a command.")
    scope = (event_id,user["id"],session,digest(f"{turn.workspace_id}:{turn.session_id}"))
    return user, session, access, scope


def add_diagnostics(response, turn):
    if turn.diagnostics:
        response["diagnostics"] = {"received_text": turn.text, "language": turn.language}
    return response


def voice_routes(store, auth, clock):
    router = APIRouter(prefix="/api")

    @router.get("/dashboard")
    def legacy_dashboard(request: Request, response: Response):
        return dashboard(request, response, LEGACY_EVENT_ID)

    @router.get("/events/{event_id}/dashboard")
    def dashboard(request: Request, response: Response, event_id: int):
        with store.connect() as db:
            db.execute("BEGIN")
            now = clock()
            user, _ = auth.identify(db, request, now)
            access = event_access(db, event_id, user["id"])
            data = scoped_dashboard(store, db, access, now)
            tag = '"' + digest(json.dumps([event_id, access.user_id, access.context, data], sort_keys=True)) + '"'
            if request.headers.get("if-none-match") == tag:
                return Response(status_code=304, headers={"ETag": tag})
            response.headers["ETag"] = tag
            return data

    @router.post("/conversation")
    def legacy_conversation(turn: Turn, request: Request):
        return conversation(turn, request, LEGACY_EVENT_ID)

    @router.post("/events/{event_id}/conversation")
    def conversation(turn: Turn, request: Request, event_id: int):
        now = clock()
        instant = int(now.timestamp())
        initial = classify(turn.text)
        intelligence = initial.intent in INTELLIGENCE_QUERIES
        reference = None if intelligence else event_reference(turn.text)
        if (reference and reference[1]) or initial.intent in QUERIES:
            with store.connect() as db:
                db.execute("BEGIN")
                user, session, access, scope = workspace_scope(db, auth, request, now, event_id, turn,
                                                               require_selected=intelligence)
                saved = db.execute(f"SELECT 1 FROM scoped_receipts WHERE {SCOPE_SQL} AND request_id=? AND expires_at>?",
                                   (*scope,turn.request_id,instant)).fetchone()
                if saved:
                    raise HTTPException(409, "This request must be retried with a new request ID.")
                teams = store.team_catalog(db, event_id)
                reference = None if intelligence else event_reference(turn.text, teams.values())
                if reference and reference[1]:
                    return add_diagnostics(handle_event_reference(db, store, turn, user, session, now, reference), turn)
                instruction = initial if intelligence else classify(turn.text, teams.values())
                if instruction.intent in QUERIES:
                    row = db.execute(f"SELECT draft FROM scoped_conversations WHERE {SCOPE_SQL} AND context=? AND expires_at>?",
                                     (*scope,access.context,instant)).fetchone()
                    draft = json.loads(row["draft"]) if row else None
                    context = VoiceContext(turn.language, turn.text, turn.replace, turn.confirmation_id, access, teams)
                    response = read_query(db, context, instruction, now, draft)
                    response["intent"] = instruction.intent.value
                    return add_diagnostics(response, turn)
        with store.connect(write=True) as db:
            user, session_hash, access, scope = workspace_scope(db, auth, request, now, event_id, turn)
            teams = store.team_catalog(db, event_id)
            reference = event_reference(turn.text, teams.values())
            special = handle_event_reference(db, store, turn, user, session_hash, now, reference)
            if special is not None:
                return add_diagnostics(special, turn)
            db.execute("DELETE FROM scoped_conversations WHERE expires_at <= ?", (instant,))
            db.execute("DELETE FROM scoped_receipts WHERE expires_at <= ?", (instant,))
            request_hash = digest(turn.model_dump_json())
            receipt = db.execute(f"""
                SELECT request_hash, response, context FROM scoped_receipts WHERE {SCOPE_SQL} AND request_id = ?
            """, (*scope, turn.request_id)).fetchone()
            row = db.execute(f"SELECT draft, context FROM scoped_conversations WHERE {SCOPE_SQL}", scope).fetchone()
            draft = json.loads(row["draft"]) if row and row["context"] == access.context else None
            if receipt:
                if receipt["request_hash"] != request_hash or receipt["context"] != access.context:
                    raise HTTPException(409, "This request must be retried with a new request ID.")
                response = json.loads(receipt["response"])
                if draft and response["draft"] == draft and draft.get("original", {}).get("version"):
                    current = db.execute("SELECT version FROM tasks WHERE event_id=? AND id=? AND deleted_at IS NULL",
                                         (event_id, draft["task_id"])).fetchone()
                    if current is None or current["version"] != draft["original"]["version"]:
                        draft = None
                        save_draft(db, scope, access.context, None, instant, turn.workspace_id)
                if response["draft"] is not None and response["draft"] != draft:
                    return add_diagnostics(reply(turn, "info", "This proposal is no longer current. Review the current instruction.",
                        "यह प्रस्ताव अब मान्य नहीं है। वर्तमान निर्देश देखें।",
                        "Yeh proposal ab active nahi hai. Current instruction dekhiye.", draft), turn)
            else:
                instruction = classify(turn.text, teams.values())
                name = db.execute("SELECT name FROM events WHERE id=?", (event_id,)).fetchone()[0]
                context = VoiceContext(turn.language, turn.text, turn.replace, turn.confirmation_id, access, teams, name)
                response = process_turn(db, context, now, draft, instruction)
                response["intent"] = instruction.intent.value
                save_draft(db, scope, access.context, response["draft"], instant, turn.workspace_id)
                db.execute("""
                    INSERT INTO scoped_receipts
                        (event_id, user_id, auth_session, conversation_id, request_id, context, request_hash, response, expires_at, workspace_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (*scope, turn.request_id, access.context, request_hash,
                      json.dumps(response, ensure_ascii=False), instant + RECEIPT_TTL, turn.workspace_id))
            if response["kind"] in MUTATIONS:
                response["dashboard"] = scoped_dashboard(store, db, access, now)
        return add_diagnostics(response, turn)

    return router
