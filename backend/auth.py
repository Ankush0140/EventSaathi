"""Local credentials, browser-session security, and event authorization."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

SESSION_SECONDS = 8 * 60 * 60
CHALLENGE_SECONDS = 15 * 60
RATE_WINDOW = 5 * 60
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,39}", re.ASCII)
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_for(token: str) -> str:
    return hmac.new(token.encode("ascii"), b"EventSaathi CSRF v1", hashlib.sha256).hexdigest()


def timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def username_key(value: str) -> str:
    value = value.strip().lower()
    if not USERNAME.fullmatch(value):
        raise ValueError("Use 3–40 letters, digits, dots, hyphens or underscores for the username.")
    return value


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 128:
        raise ValueError("Use a password of 12–128 characters.")
    return PASSWORD_HASHER.hash(password)


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    return PASSWORD_HASHER.hash(new_token())


def verify_password(encoded: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        return False


@dataclass(frozen=True)
class AuthConfig:
    mode: str = "https"

    def __post_init__(self):
        if self.mode not in {"https", "localhost"}:
            raise ValueError("EVENTSAATHI_AUTH_MODE must be 'https' or 'localhost'.")

    @property
    def secure(self):
        return self.mode == "https"

    def cookie(self, name):
        return ("__Host-" if self.secure else "") + "eventsaathi-" + name

    def set_cookie(self, response, name, value, max_age):
        response.set_cookie(self.cookie(name), value, max_age=max_age, path="/", httponly=True,
                            secure=self.secure, samesite="strict")

    def clear_cookie(self, response, name):
        response.delete_cookie(self.cookie(name), path="/", httponly=True, secure=self.secure, samesite="strict")

    async def enforce(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/") or path == "/api/health":
            return await call_next(request)
        if self.secure and request.url.scheme != "https":
            response = JSONResponse({"detail": "HTTPS is required for account and event access."}, status_code=403)
        elif not self.secure and request.url.hostname not in LOOPBACK:
            response = JSONResponse({"detail": "Local development requires a localhost address."}, status_code=403)
        else:
            origin = request.headers.get("origin")
            expected = f"{request.url.scheme}://{request.url.netloc}"
            unsafe = request.method not in {"GET", "HEAD", "OPTIONS"}
            if unsafe and ((origin is not None and origin != expected)
                           or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}):
                response = JSONResponse({"detail": "Cross-origin changes are blocked."}, status_code=403)
            else:
                response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def challenge(self, request, response):
        token = request.cookies.get(self.cookie("challenge"), "")
        if not TOKEN.fullmatch(token):
            token = new_token()
        self.set_cookie(response, "challenge", token, CHALLENGE_SECONDS)
        return csrf_for(token)

    def verify_csrf(self, request, *, challenge=False):
        name = "challenge" if challenge else "session"
        token = request.cookies.get(self.cookie(name), "")
        supplied = request.headers.get("x-csrf-token", "")
        if (not TOKEN.fullmatch(token) or not re.fullmatch(r"[a-f0-9]{64}", supplied)
                or not hmac.compare_digest(supplied, csrf_for(token))):
            raise HTTPException(403, "The security token is missing or expired.")

    def identify(self, db, request, now, *, write=False):
        token = request.cookies.get(self.cookie("session"), "")
        if not TOKEN.fullmatch(token):
            raise HTTPException(401, "Please sign in.")
        session_hash = digest(token)
        user = db.execute("""
            SELECT users.id, users.username, users.display_name, auth_sessions.expires_at
            FROM auth_sessions JOIN users ON users.id = auth_sessions.user_id
            WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > ? AND users.disabled_at IS NULL
        """, (session_hash, timestamp(now))).fetchone()
        if user is None:
            raise HTTPException(401, "Your session expired. Please sign in again.")
        if write:
            self.verify_csrf(request)
        return user, session_hash


@dataclass(frozen=True)
class EventAccess:
    event_id: int
    user_id: int
    role: str
    team_id: str | None
    status: str = "active"

    @property
    def manager(self):
        return self.role == "manager"

    @property
    def context(self):
        return f"{self.role}:{self.team_id or ''}:{self.status}"

    def require_writable(self):
        if self.status == "archived":
            raise HTTPException(409, "This event is archived and read-only.")

    def may_complete(self, assigned_team_id, assignee_user_id):
        return self.manager or (assigned_team_id == self.team_id and assignee_user_id in (None, self.user_id))


def event_access(db, event_id, user_id, *, manager=False):
    row = db.execute("""
        SELECT role, team_id, events.status FROM event_memberships JOIN events ON events.id = event_id
        WHERE event_id = ? AND user_id = ? AND revoked_at IS NULL
    """, (event_id, user_id)).fetchone()
    if row is None or (row["role"] == "member" and row["team_id"] is None):
        raise HTTPException(404, "Event not found.")
    if manager and row["role"] != "manager":
        raise HTTPException(403, "Only an event manager can do that.")
    return EventAccess(event_id, user_id, row["role"], row["team_id"], row["status"])


def user_events(db, user_id):
    return [dict(row) for row in db.execute("""
        SELECT events.id, events.name, event_memberships.role, event_memberships.team_id
        FROM event_memberships JOIN events ON events.id = event_memberships.event_id
        WHERE user_id = ? AND revoked_at IS NULL ORDER BY events.event_date DESC, events.id
    """, (user_id,))]


def issue_session(db, user_id, now):
    token = new_token()
    expiry = timestamp(now + timedelta(seconds=SESSION_SECONDS))
    db.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (timestamp(now),))
    db.execute("INSERT INTO auth_sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
               (digest(token), user_id, timestamp(now), expiry))
    return token, expiry


def reserve_attempt(store, request, now, action, account=None):
    """Update counters before hashing passwords, including unsuccessful attempts."""
    peer = request.client.host if request.client else "unknown"
    limits = [(digest(f"{action}:peer:{peer}"), 25 if action == "login" else 8)]
    if account is not None:
        limits.append((digest(f"{action}:peer:{peer}:account:{account}"), 5))
    instant = int(now.timestamp())
    with store.connect(write=True) as db:
        db.execute("DELETE FROM auth_rate_limits WHERE expires_at <= ?", (instant,))
        for key, limit in limits:
            count = db.execute("SELECT count, expires_at FROM auth_rate_limits WHERE bucket = ?", (key,)).fetchone()
            if count and count["count"] >= limit:
                raise HTTPException(429, "Too many attempts. Try again shortly.",
                                    headers={"Retry-After": str(count["expires_at"] - instant)})
        db.executemany("""
            INSERT INTO auth_rate_limits VALUES (?, ?, 1)
            ON CONFLICT(bucket) DO UPDATE SET count = count + 1
        """, ((key, instant + RATE_WINDOW) for key, _ in limits))
