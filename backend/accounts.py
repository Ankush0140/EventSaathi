"""Account, sign-in and enrollment HTTP endpoints."""

from datetime import datetime
import sqlite3

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .auth import (
    PASSWORD_HASHER, SESSION_SECONDS, csrf_for, digest, dummy_hash, issue_session,
    reserve_attempt, timestamp, user_events, username_key, verify_password,
)


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=80)
    password: SecretStr = Field(min_length=1, max_length=128)


class Enrollment(SignIn):
    password: SecretStr = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)
    code: SecretStr = Field(min_length=43, max_length=43)


class Redemption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: SecretStr = Field(min_length=43, max_length=43)


def session_view(db, user, csrf, expires_at, now):
    return {"user": {key: user[key] for key in ("id", "username", "display_name")},
            "events": user_events(db, user["id"]), "csrf_token": csrf, "expires_at": expires_at,
            "expires_in": max(0, int((datetime.fromisoformat(expires_at) - now).total_seconds()))}


def account_routes(store, auth, clock):
    router = APIRouter(prefix="/api/auth")

    @router.get("/csrf")
    def csrf(request: Request, response: Response):
        return {"csrf_token": auth.challenge(request, response)}

    @router.get("/session")
    def session(request: Request):
        with store.connect() as db:
            db.execute("BEGIN")
            now = clock()
            user, _ = auth.identify(db, request, now)
            return session_view(db, user, csrf_for(request.cookies[auth.cookie("session")]), user["expires_at"], now)

    def start_session(db, response, request, user, now):
        old = request.cookies.get(auth.cookie("session"))
        if old:
            db.execute("UPDATE auth_sessions SET revoked_at = ? WHERE token_hash = ?", (timestamp(now), digest(old)))
        token, expires_at = issue_session(db, user["id"], now)
        auth.set_cookie(response, "session", token, SESSION_SECONDS)
        auth.clear_cookie(response, "challenge")
        return session_view(db, user, csrf_for(token), expires_at, now)

    @router.post("/login")
    def login(payload: SignIn, request: Request, response: Response):
        auth.verify_csrf(request, challenge=True)
        now = clock()
        try:
            name = username_key(payload.username)
        except ValueError:
            name = None
        reserve_attempt(store, request, now, "login", account=name or "invalid")
        with store.connect() as db:
            account = db.execute("""
                SELECT id, username, display_name, password_hash
                FROM users WHERE username = ? AND disabled_at IS NULL
            """, (name,)).fetchone()
        password = payload.password.get_secret_value()
        encoded = account["password_hash"] if account else dummy_hash()
        if not verify_password(encoded, password) or account is None:
            raise HTTPException(401, "Username or password is incorrect.")
        updated_hash = PASSWORD_HASHER.hash(password) if PASSWORD_HASHER.check_needs_rehash(encoded) else encoded
        with store.connect(write=True) as db:
            updated = db.execute("""
                UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ? AND disabled_at IS NULL
            """, (updated_hash, account["id"], encoded))
            if updated.rowcount != 1:
                raise HTTPException(401, "Username or password is incorrect.")
            return start_session(db, response, request, account, now)

    @router.post("/logout")
    def logout(request: Request, response: Response):
        now = clock()
        with store.connect(write=True) as db:
            _, session_hash = auth.identify(db, request, now, write=True)
            db.execute("UPDATE auth_sessions SET revoked_at = ? WHERE token_hash = ?", (timestamp(now), session_hash))
            # Pending work in this browser session cannot be resumed after signing in again.
            db.execute("DELETE FROM scoped_conversations WHERE auth_session = ?", (session_hash,))
        auth.clear_cookie(response, "session")
        return {"ok": True}

    def available_code(db, code_hash, now, username=None):
        row = db.execute("""
            SELECT code.event_id, code.team_id FROM enrollment_codes AS code
            JOIN event_memberships AS issuer ON issuer.event_id = code.event_id AND issuer.user_id = code.issued_by
            JOIN users ON users.id = issuer.user_id
            JOIN events ON events.id = code.event_id
            WHERE code_hash = ? AND consumed_at IS NULL AND expires_at > ?
              AND code.target_username IS ? AND events.status <> 'archived'
              AND issuer.role = 'manager' AND issuer.revoked_at IS NULL AND users.disabled_at IS NULL
        """, (code_hash, int(now.timestamp()), username)).fetchone()
        if row is None:
            raise HTTPException(400, "Enrollment code is invalid, expired or already used.")
        return row

    @router.post("/enroll", status_code=201)
    def enroll(payload: Enrollment, request: Request, response: Response):
        auth.verify_csrf(request, challenge=True)
        reserve_attempt(store, request, clock(), "enrollment")
        try:
            name = username_key(payload.username)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        label = payload.display_name.strip()
        if not label:
            raise HTTPException(422, "Enter a display name.")
        code_hash = digest(payload.code.get_secret_value())
        with store.connect() as db:
            available_code(db, code_hash, clock())
        encoded = PASSWORD_HASHER.hash(payload.password.get_secret_value())
        now = clock()
        with store.connect(write=True) as db:
            code = available_code(db, code_hash, now)
            try:
                user_id = db.execute("""
                    INSERT INTO users (username, display_name, password_hash) VALUES (?, ?, ?)
                """, (name, label, encoded)).lastrowid
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "That username is unavailable.") from error
            db.execute("""
                INSERT INTO event_memberships (event_id, user_id, role, team_id) VALUES (?, ?, 'member', ?)
            """, (code["event_id"], user_id, code["team_id"]))
            db.execute("UPDATE enrollment_codes SET consumed_at = ? WHERE code_hash = ?",
                       (int(now.timestamp()), code_hash))
            return start_session(db, response, request, {"id": user_id, "username": name, "display_name": label}, now)

    @router.post("/redeem-invitation")
    def redeem(payload: Redemption, request: Request):
        now = clock()
        with store.connect() as db:
            auth.identify(db, request, now, write=True)
        reserve_attempt(store, request, now, "invitation")
        code_hash = digest(payload.code.get_secret_value())
        with store.connect(write=True) as db:
            now = clock()
            user, _ = auth.identify(db, request, now, write=True)
            code = available_code(db, code_hash, now, user["username"])
            result = db.execute("""
                INSERT INTO event_memberships (event_id,user_id,role,team_id) VALUES (?,?,'member',?)
                ON CONFLICT(event_id,user_id) DO NOTHING
            """, (code["event_id"], user["id"], code["team_id"]))
            if not result.rowcount:
                raise HTTPException(409, "This account already has a membership for this event.")
            db.execute("UPDATE enrollment_codes SET consumed_at=? WHERE code_hash=?", (int(now.timestamp()),code_hash))
            token = request.cookies[auth.cookie("session")]
            return session_view(db, user, csrf_for(token), user["expires_at"], now)

    return router
