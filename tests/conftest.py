from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

from backend.auth import AuthConfig, csrf_for, digest, issue_session, timestamp
from backend.main import create_app
from backend.store import Store

_test_sessions = {}


@contextmanager
def authorized_client(path, clock):
    """Provide one browser session per fixture DB for existing workflow regressions."""
    path = Path(path)
    with TestClient(create_app(path, clock, auth_mode="https"), base_url="https://testserver") as client:
        with Store(path).connect(write=True) as db:
            user = db.execute("SELECT id FROM users WHERE username = 'fixture-manager'").fetchone()
            if user:
                user_id = user["id"]
            else:
                user_id = db.execute("""
                    INSERT INTO users (username, display_name, password_hash) VALUES ('fixture-manager', 'Manager', 'unused')
                """).lastrowid
                db.execute("INSERT INTO event_memberships (event_id,user_id,role) VALUES (1,?,'manager')", (user_id,))
            token, confirmations, requests = _test_sessions.get(path, (None, {}, {}))
            if not token or not db.execute("""
                SELECT 1 FROM auth_sessions WHERE token_hash = ? AND expires_at > ?
            """, (digest(token), timestamp(clock()))).fetchone():
                token, _ = issue_session(db, user_id, clock())
                confirmations, requests = {}, {}
                _test_sessions[path] = (token, confirmations, requests)
        client.cookies.set(AuthConfig().cookie("session"), token)
        client.headers["x-csrf-token"] = csrf_for(token)
        client.confirmations = confirmations
        client.voice_requests = requests
        yield client
