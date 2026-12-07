from contextlib import contextmanager, closing
from datetime import datetime, timedelta
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.auth import AuthConfig, digest, verify_password
from backend.event import IST
from backend.main import create_app
from backend.migrate import create_migrated_copy
from backend.migrations import migrate_event_ownership
from backend.setup_manager import bootstrap_manager
from backend.store import Store

NOW = datetime(2026, 12, 7, 11, 0, tzinfo=IST)
# Synthetic fixture values, never application defaults.
TEST_PASSWORD = "synthetic-passphrase-for-tests"
COOKIE = AuthConfig().cookie("session")
EVENT_DETAILS = {"name": "Second festival", "venue": "Main hall", "city": "Pune",
                 "duration": "2 days", "event_date": "2026-12-07"}


@pytest.fixture
def environment(tmp_path):
    path = tmp_path / "auth.sqlite3"
    tick = [NOW]
    store = Store(path)
    store.initialize(tick[0])
    manager = bootstrap_manager(store, "fixture-owner", "Festival manager", TEST_PASSWORD)
    return create_app(path, lambda: tick[0], auth_mode="https"), store, tick, manager


@contextmanager
def browser(app, base_url="https://testserver"):
    with TestClient(app, base_url=base_url) as client:
        yield client


def challenge(client, path, body, *, install_session=True):
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(path, json=body, headers={"x-csrf-token": token})
    if install_session and response.is_success:
        client.headers["x-csrf-token"] = response.json()["csrf_token"]
    return response


def login(client, username="fixture-owner", password=TEST_PASSWORD):
    return challenge(client, "/api/auth/login", {"username": username, "password": password})


def invite(client, team="production", event=1):
    response = client.post(f"/api/events/{event}/enrollment-codes", json={"team_id": team})
    assert response.status_code == 201, response.text
    return response.json()["code"]


def enroll(client, code, name="crew-person"):
    return challenge(client, "/api/auth/enroll", {
        "username": name, "display_name": name.title(), "password": TEST_PASSWORD, "code": code,
    })


def voice(client, text, *, event=1, session="test-conversation", confirmation=None, request_id=None, language="en"):
    return client.post(f"/api/events/{event}/conversation", json={
        "session_id": session, "request_id": request_id or uuid4().hex,
        "text": text, "language": language, "confirmation_id": confirmation,
    })


def confirm(client, proposal, *, event=1, session="test-conversation", language="en", text="Yes"):
    assert proposal.status_code == 200 and proposal.json()["kind"] == "confirm", proposal.text
    return voice(client, text, event=event, session=session, language=language,
                 confirmation=proposal.json()["draft"]["confirmation_id"])


def create_task(client, title="Flower arrangement", team="production", event=1):
    result = confirm(client, voice(client, f"Assign {title} to {team} by 7 PM today", event=event), event=event)
    assert result.status_code == 200 and result.json()["kind"] == "created", result.text
    return next(task for task in result.json()["dashboard"]["tasks"] if task["title"] == title)


def test_bootstrap_argon2id_login_and_cookie_flags(environment):
    app, store, _, manager = environment
    with pytest.raises(ValueError, match="first account"):
        bootstrap_manager(store, "second-owner", "Another manager", TEST_PASSWORD)
    with store.connect() as db:
        row = db.execute("SELECT username, password_hash FROM users WHERE id = ?", (manager,)).fetchone()
        assert row["password_hash"].startswith("$argon2id$")
        assert TEST_PASSWORD not in row["password_hash"]
        assert verify_password(row["password_hash"], TEST_PASSWORD)

    with browser(app) as client:
        signed_in = login(client, "FIXTURE-OWNER")
        assert signed_in.status_code == 200, signed_in.text
        assert signed_in.json()["events"] == [{"id": 1, "name": "Udaan Creative Summit", "role": "manager", "team_id": None}]
        session_cookie = next(value.lower() for value in signed_in.headers.get_list("set-cookie")
                              if value.startswith(COOKIE + "="))
        assert all(flag in session_cookie for flag in ("httponly", "samesite=strict", "secure", "max-age=28800"))
        token = client.cookies.get(COOKIE)
        with store.connect() as db:
            assert db.execute("SELECT token_hash FROM auth_sessions").fetchone()[0] == digest(token)
        assert client.get("/api/auth/session").json() == signed_in.json()
        assert client.get("/api/auth/session").headers["cache-control"] == "no-store"


def test_failed_logins_are_generic_and_validation_does_not_echo_password(environment):
    app, _, _, _ = environment
    with browser(app) as client:
        failures = [login(client, "fixture-owner", "incorrect-value"), login(client, "missing-user", TEST_PASSWORD)]
        assert all(result.status_code == 401 for result in failures)
        assert failures[0].json() == failures[1].json()
        assert client.cookies.get(COOKIE) is None
        bad_secret = "fixture-secret-" * 12
        bad = login(client, "fixture-owner", bad_secret)
        assert bad.status_code == 422 and bad_secret not in bad.text


def test_session_expiration_logout_and_replay_revocation(environment):
    app, store, tick, _ = environment
    with browser(app) as client:
        assert login(client).status_code == 200
        cached = client.cookies.get(COOKIE)
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/session").status_code == 401
        client.cookies.set(COOKIE, cached)
        assert client.get("/api/events/1/dashboard").status_code == 401
        with store.connect() as db:
            assert db.execute("SELECT revoked_at FROM auth_sessions WHERE token_hash = ?", (digest(cached),)).fetchone()[0]
        client.cookies.clear()
        assert login(client).status_code == 200
        tick[0] += timedelta(hours=8)
        assert client.get("/api/auth/session").status_code == 401
        assert voice(client, "List pending tasks").status_code == 401


def test_csrf_required_for_pre_auth_and_account_mutations(environment):
    app, _, _, _ = environment
    with browser(app) as client:
        payload = {"username": "fixture-owner", "password": TEST_PASSWORD}
        assert client.post("/api/auth/login", json=payload).status_code == 403
        assert client.post("/api/auth/enroll", json={
            **payload, "display_name": "Test user", "code": "a" * 43,
        }).status_code == 403
        assert login(client).status_code == 200
        csrf = client.headers["x-csrf-token"]
        assert client.post("/api/auth/logout", headers={"x-csrf-token": "wrong"}).status_code == 403
        foreign = client.post("/api/events", json=EVENT_DETAILS,
                              headers={"origin": "https://another.test", "x-csrf-token": csrf})
        assert foreign.status_code == 403
        assert client.post("/api/events", json=EVENT_DETAILS,
                           headers={"sec-fetch-site": "same-site"}).status_code == 403
        assert client.post("/api/events", json=EVENT_DETAILS,
                           headers={"origin": "https://testserver"}).status_code == 201


def test_rate_limit_applies_to_bad_credentials_and_recovers(environment):
    app, _, tick, _ = environment
    with browser(app) as client:
        for _ in range(5):
            assert login(client, password="rejected").status_code == 401
        limited = login(client)
        assert limited.status_code == 429
        assert 0 < int(limited.headers["Retry-After"]) <= 300
        tick[0] += timedelta(seconds=301)
        assert login(client).status_code == 200


def test_only_loopback_dev_or_https_can_access_auth_endpoints(tmp_path):
    app = create_app(tmp_path / "dev.sqlite3", lambda: NOW, auth_mode="localhost")
    with browser(app, "http://localhost:3000") as client:
        response = client.get("/api/auth/csrf")
        assert response.status_code == 200
        assert "secure" not in response.headers["set-cookie"].lower()
    with browser(app, "http://192.0.2.10:3000") as client:
        assert client.get("/api/auth/csrf").status_code == 403
    app = create_app(tmp_path / "shared.sqlite3", lambda: NOW, auth_mode="https")
    with browser(app, "http://localhost:3000") as client:
        assert client.get("/api/auth/csrf").status_code == 403


def test_anonymous_access_denied_for_both_old_and_event_routes(environment):
    app, _, _, _ = environment
    with browser(app) as client:
        assert client.get("/api/health").status_code == 200
        for path in ("/api/dashboard", "/api/events/1/dashboard", "/api/events/1/tasks", "/api/events/1/members"):
            assert client.get(path).status_code == 401
        payload = {"session_id": "test-conversation", "request_id": uuid4().hex, "text": "List pending tasks"}
        for path in ("/api/conversation", "/api/events/1/conversation"):
            assert client.post(path, json=payload).status_code == 401


def test_enrollment_is_scoped_single_use_hashed_and_expiring(environment):
    app, store, tick, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).status_code == 200
        code = invite(manager, "technical")
        expiring = invite(manager)
        with store.connect() as db:
            assert db.execute("SELECT team_id FROM enrollment_codes WHERE code_hash = ?", (digest(code),)).fetchone()[0] == "technical"
            assert db.execute("SELECT count(*) FROM enrollment_codes WHERE code_hash = ?", (code,)).fetchone()[0] == 0
        privilege = challenge(member, "/api/auth/enroll", {
            "username": "attempted-manager", "display_name": "Attempt", "password": TEST_PASSWORD,
            "code": code, "role": "manager",
        })
        assert privilege.status_code == 422
        joined = enroll(member, code).json()
        assert joined["events"][0]["role"] == "member" and joined["events"][0]["team_id"] == "technical"
        assert enroll(member, code, "reuse-person").status_code == 400
        tick[0] += timedelta(minutes=30)
        assert enroll(member, expiring, "expired-person").status_code == 400
        member.cookies.clear()
        assert login(member, "crew-person").json()["events"][0]["role"] == "member"


def test_manager_creates_event_team_and_scoped_voice_task(environment):
    app, store, _, manager_id = environment
    with browser(app) as manager:
        assert login(manager).status_code == 200
        event = manager.post("/api/events", json=EVENT_DETAILS).json()["id"]
        assert manager.put(f"/api/events/{event}/details", json={**EVENT_DETAILS, "name": "Renamed event"}).status_code == 200
        team = {"name": "Decor", "hindi_name": "सजावट", "aliases": ["rang sajavat"]}
        assert manager.put(f"/api/events/{event}/teams/decor", json=team).status_code == 200
        proposal = voice(manager, "Flower arch 7 PM tak rang sajavat ko assign karo", event=event, language="hinglish")
        result = confirm(manager, proposal, event=event, language="hinglish", text="haan")
        assert result.json()["kind"] == "created"
        assert result.json()["dashboard"]["event"]["name"] == "Renamed event"
        assert [row["title"] for row in result.json()["dashboard"]["tasks"]] == ["Flower arch"]
        assert all(row["title"] != "Flower arch" for row in manager.get("/api/events/1/tasks").json())
        with store.connect() as db:
            actor = db.execute("SELECT actor_user_id FROM activity WHERE event_id = ?", (event,)).fetchone()[0]
            assert actor == manager_id


def test_member_can_only_view_team_and_complete_permitted_tasks(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as teammate:
        assert login(manager).status_code == 200
        assert enroll(member, invite(manager)).status_code == 201
        second = enroll(teammate, invite(manager), "second-crew").json()["user"]["id"]
        own = create_task(manager, "Flower arch")
        other = create_task(manager, "Banner setup")
        assignment = manager.put(f"/api/events/1/tasks/{other['id']}/assignment", json={
            "team_id": "production", "assignee_user_id": second, "version": 1,
        })
        assert assignment.status_code == 200
        dashboard = member.get("/api/events/1/dashboard").json()
        assert {task["team"] for task in dashboard["tasks"]} == {"production"}
        assert next(task for task in dashboard["tasks"] if task["id"] == other["id"])["can_complete"] is False
        assert "Sound check" not in voice(member, "List pending tasks").json()["message"]
        assert voice(member, f"Complete task #{other['id']}").status_code == 403
        assert voice(member, "Assign new task to production by 7 PM today").status_code == 403
        assert voice(member, f"Delete task #{own['id']}").status_code == 403
        assert member.post("/api/events/1/enrollment-codes", json={"team_id": "production"}).status_code == 403
        assert member.get("/api/events/1/members").status_code == 403
        assert member.put("/api/events/1/teams/production", json={"name": "Hijacked label"}).status_code == 403
        assert member.put(f"/api/events/1/members/{second}", json={"role": "manager"}).status_code == 403
        assert member.post("/api/events", json=EVENT_DETAILS).status_code == 403
        result = confirm(member, voice(member, f"Task #{own['id']} complete mark karo", language="hinglish"),
                         language="hinglish", text="haan")
        assert result.json()["kind"] == "completed"


def test_membership_revocation_and_cross_event_access(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).status_code == 200
        second_event = manager.post("/api/events", json=EVENT_DETAILS).json()["id"]
        user_id = enroll(member, invite(manager)).json()["user"]["id"]
        for path in ("dashboard", "tasks", "members"):
            assert member.get(f"/api/events/{second_event}/{path}").status_code == 404
        assert voice(member, "List pending tasks", event=second_event).status_code == 404
        assert member.post(f"/api/events/{second_event}/enrollment-codes", json={"team_id": "production"}).status_code == 404
        assert manager.put(f"/api/events/1/members/{user_id}", json={
            "role": "member", "team_id": "production", "active": False,
        }).status_code == 200
        assert member.get("/api/auth/session").json()["events"] == []
        assert member.get("/api/dashboard").status_code == 404


def test_confirmation_and_idempotency_bound_to_user_event_and_login_session(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as second_signin, browser(app) as member:
        assert login(manager).status_code == 200
        assert login(second_signin).status_code == 200
        second_event = manager.post("/api/events", json=EVENT_DETAILS).json()["id"]
        assert enroll(member, invite(manager)).status_code == 201
        draft = voice(manager, "Assign flower display to production by 7 PM today")
        token = draft.json()["draft"]["confirmation_id"]
        assert voice(manager, "Yes").json()["kind"] == "confirm"
        assert voice(second_signin, "Yes", confirmation=token).json()["kind"] == "info"
        assert voice(member, "Yes", confirmation=token).json()["kind"] == "info"
        assert voice(manager, "Yes", event=second_event, confirmation=token).json()["kind"] == "info"
        request_id = uuid4().hex
        result = voice(manager, "Yes", confirmation=token, request_id=request_id)
        assert result.json()["kind"] == "created"
        assert voice(manager, "Yes", confirmation=token, request_id=request_id).json() == result.json()
        assert voice(manager, "List completed tasks", request_id=request_id).status_code == 409
        assert voice(member, "Yes", confirmation=token, request_id=request_id).json()["kind"] == "info"


def test_confirmation_rechecks_version_and_assignment(environment):
    app, store, _, _ = environment
    with browser(app) as manager, browser(app) as first, browser(app) as second:
        assert login(manager).status_code == 200
        assert enroll(first, invite(manager), "first-crew-person").status_code == 201
        assignee = enroll(second, invite(manager), "other-crew-person").json()["user"]["id"]
        task = create_task(manager, "Table arrangement")
        draft = voice(first, f"Complete task #{task['id']}")
        path = f"/api/events/1/tasks/{task['id']}/assignment"
        payload = {"team_id": "production", "assignee_user_id": assignee, "version": 1}
        assert manager.put(path, json=payload).status_code == 200
        assert manager.put(path, json=payload).status_code == 409
        assert confirm(first, draft).json()["kind"] == "info"
        draft = voice(second, f"Complete task #{task['id']}")
        # A writer bypassing the version convention still cannot bypass authorization.
        with store.connect(write=True) as db:
            db.execute("UPDATE tasks SET assignee_user_id = (SELECT id FROM users WHERE username = ?) WHERE id = ?",
                       ("first-crew-person", task["id"]))
        assert confirm(second, draft).status_code == 403
        assert next(row for row in manager.get("/api/events/1/tasks").json() if row["id"] == task["id"])["status"] == "open"


def test_phase_one_must_be_migrated_through_a_copy(tmp_path):
    source = tmp_path / "phase1.sqlite3"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        migrate_event_ownership(db, NOW, False)
        db.execute("PRAGMA user_version=1")
    before = source.read_bytes()
    with pytest.raises(ValueError, match="version 1 database left untouched"):
        Store(source).initialize(NOW)
    destination = create_migrated_copy(source, tmp_path / "phase2.sqlite3", now=NOW)
    with closing(sqlite3.connect(destination)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 6
    assert source.read_bytes() == before


def test_manager_cannot_manage_an_event_owned_by_another_manager(environment):
    app, store, _, _ = environment
    with browser(app) as manager, browser(app) as other:
        assert login(manager).status_code == 200
        other_id = enroll(other, invite(manager), "independent-manager").json()["user"]["id"]
        with store.connect(write=True) as db:
            event_id = db.execute(
                "INSERT INTO events (name,venue,city,duration,event_date) VALUES ('Separate','Hall','Pune','1 day','2026-12-07')"
            ).lastrowid
            db.execute("INSERT INTO event_memberships (event_id,user_id,role) VALUES (?,?,'manager')",
                       (event_id, other_id))
        assert other.get(f"/api/events/{event_id}/dashboard").status_code == 200
        assert manager.get(f"/api/events/{event_id}/dashboard").status_code == 404
        assert manager.get(f"/api/events/{event_id}/tasks").status_code == 404
        assert manager.put(f"/api/events/{event_id}/details", json=EVENT_DETAILS).status_code == 404
        assert manager.put(f"/api/events/{event_id}/teams/production", json={"name": "Production"}).status_code == 404
        assert manager.put(f"/api/events/{event_id}/members/{other_id}", json={"role": "manager"}).status_code == 404
        assert voice(manager, "Assign stage to production by 7 PM today", event=event_id).status_code == 404
