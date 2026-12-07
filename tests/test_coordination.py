from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Barrier
from uuid import uuid4

import pytest

from backend.migrate import create_migrated_copy
from backend.migrations import MIGRATIONS
from test_auth import NOW, browser, confirm, create_task, enroll, environment, invite, login, voice
from test_events import event, templates


ROOT = "/api/events/1"


def snapshot(client, event_id=1, tag=None):
    return client.get(f"/api/events/{event_id}/dashboard", headers={"If-None-Match": tag} if tag else {})


def assign(client, task, user, event_id=1):
    return client.put(f"/api/events/{event_id}/tasks/{task['id']}/assignment",
                      json={"version": task["version"], "team_id": task["team"], "assignee_user_id": user})


def turn(client, workspace, event_id, text, *, token=None):
    return client.post(f"/api/events/{event_id}/conversation", json={
        "session_id": "same-session-id-on-purpose", "request_id": uuid4().hex,
        "workspace_id": workspace, "text": text, "confirmation_id": token,
    })


def current(data, task_id):
    return next(row for row in data["tasks"] if row["id"] == task_id)


def test_two_users_conditionally_sync_assign_start_and_complete(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as other, browser(app) as guest:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert enroll(other, invite(manager), "second-member").is_success
        member_id = member.get("/api/auth/session").json()["user"]["id"]
        manager_tag = snapshot(manager).headers["etag"]
        member_tag = snapshot(member).headers["etag"]
        assert snapshot(member, tag=member_tag).status_code == 304
        assert snapshot(member, tag=manager_tag).status_code == 200
        assert snapshot(guest, tag=manager_tag).status_code == 401
        secret_event = event(manager)
        assert snapshot(member, secret_event, manager_tag).status_code == 404

        task = create_task(manager, "Check stage truss")
        assert assign(manager, task, member_id).is_success
        member_view = snapshot(member, tag=member_tag)
        own = current(member_view.json(), task["id"])
        assert member_view.status_code == 200 and own["can_complete"]
        assert own["assignee_user_id"] == member_id
        assert not current(snapshot(other).json(), task["id"])["can_complete"]
        endpoint = f"{ROOT}/tasks/{task['id']}"
        assert other.patch(endpoint, json={"version": own["version"], "status": "in_progress"}).status_code == 403
        assert member.patch(endpoint, json={"version": own["version"], "priority": "urgent"}).status_code == 403
        started = member.patch(endpoint, json={"version": own["version"], "status": "in_progress"})
        assert started.is_success, started.text
        assert current(snapshot(manager, tag=manager_tag).json(), task["id"])["status"] == "in_progress"
        done = member.patch(endpoint, json={"version": started.json()["version"], "status": "completed"})
        assert done.is_success, done.text
        completed = snapshot(manager).json()
        assert current(completed, task["id"])["status"] == "completed"
        assert completed["activity"][0]["actor"] == "Crew-Person"
        assert member.patch(endpoint, json={"version": done.json()["version"], "status": "pending"}).status_code == 403


def test_notification_ownership_retries_deadlines_priorities_and_reassignment(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as other:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert enroll(other, invite(manager), "second-member").is_success
        member_id = member.get("/api/auth/session").json()["user"]["id"]
        task = create_task(manager, "Rig lighting")
        assert assign(manager, task, member_id).is_success
        assert assign(manager, task, member_id).status_code == 409
        task = current(snapshot(manager).json(), task["id"])
        endpoint = f"{ROOT}/tasks/{task['id']}"
        changes = {"version": task["version"], "priority": "urgent", "due_at": "2026-12-07T18:00:00+05:30"}
        assert manager.patch(endpoint, json=changes).is_success
        assert manager.patch(endpoint, json=changes).status_code == 409
        snapshot_member = snapshot(member).json()
        rows = snapshot_member["notifications"]
        assert snapshot_member["unread_count"] == 4
        assert sum("urgent" in item["message"] for item in rows) == 1
        assert sum("deadline" in item["message"] for item in rows) == 1
        read = f"{ROOT}/notifications/{rows[0]['id']}/read"
        assert other.post(read).status_code == 404
        assert member.post(read).is_success and member.post(read).is_success
        assert snapshot(member).json()["unread_count"] == 3
        assert "deadline_changed" in {item["action"] for item in snapshot(manager).json()["activity"]}


def test_workspace_switch_and_confirm_are_independent_across_tabs(environment):
    app, _, _, _ = environment
    a, b = "workspace-tab-a", "workspace-tab-b"
    with browser(app) as manager:
        assert login(manager).is_success
        event_id = event(manager)
        templates(manager, event_id)
        for tab in (a, b):
            assert manager.post(ROOT + "/select", json={"workspace_id": tab}).is_success
        first = turn(manager, a, 1, "Assign Test stage to production by 7 PM today").json()["draft"]
        second = turn(manager, b, 1, "Assign Test projector to production by 7 PM today").json()["draft"]
        assert first["confirmation_id"] != second["confirmation_id"]
        wrong = turn(manager, b, 1, "Yes", token=first["confirmation_id"]).json()
        assert wrong["kind"] == "confirm"
        assert turn(manager, a, 1, "Switch to Goa Wedding").json()["switch_event_id"] == event_id
        assert turn(manager, a, 1, "Yes", token=first["confirmation_id"]).status_code == 409
        assert turn(manager, a, event_id, "Yes", token=first["confirmation_id"]).json()["kind"] == "info"
        assert turn(manager, b, 1, "Yes", token=second["confirmation_id"]).json()["kind"] == "created"
        assert not snapshot(manager, event_id).json()["tasks"]
        assert manager.post(ROOT + "/select", json={"workspace_id": a}).is_success
        assert turn(manager, a, 1, "Yes", token=first["confirmation_id"]).json()["kind"] == "info"


def test_concurrent_updates_and_voice_confirmation_use_task_version(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        task = create_task(manager, "Inspect backdrop")
        proposal = voice(member, "Mark Inspect backdrop as completed")
        endpoint = f"{ROOT}/tasks/{task['id']}"
        gate = Barrier(2)
        def change(client, **values):
            gate.wait(timeout=5)
            return client.patch(endpoint, json={"version": task["version"], **values}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(change, manager, priority="high")
            b = pool.submit(change, member, status="in_progress")
            assert sorted([a.result(timeout=10), b.result(timeout=10)]) == [200, 409]
        response = confirm(member, proposal)
        assert response.json()["kind"] == "info" and "changed" in response.json()["message"]
        assert current(snapshot(manager).json(), task["id"])["version"] == task["version"] + 1


@pytest.mark.parametrize("language,start,done,query", [
    ("en", "Mark Stage setup as in progress", "Mark Stage setup as completed", "Show my pending tasks"),
    ("hinglish", "Stage setup start ho gaya", "Stage setup complete ho gaya", "Mere pending tasks batao"),
    ("hi", "मंच की सजावट शुरू हो गई है।", "मंच की सजावट पूरी हो गई है।", "मेरे बाकी काम बताओ।"),
])
def test_multilingual_execution_reads_back_event_and_task(environment, language, start, done, query):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        title = start.split(" शुरू")[0] if language == "hi" else "Stage setup"
        task = create_task(manager, title)
        name = snapshot(manager).json()["event"]["name"]
        pending = voice(member, query, language=language).json()
        assert pending["intent"] == "my_pending" and task["id"] in [row["id"] for row in pending["items"]]
        for words, kind in [(start, "started"), (done, "completed")]:
            proposal = voice(member, words, language=language)
            assert name in proposal.json()["message"] and title in proposal.json()["message"]
            assert confirm(member, proposal, language=language).json()["kind"] == kind


def test_overdue_and_ist_briefing_ignore_completed_and_yesterday_filter(environment):
    app, _, tick, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        task = create_task(manager, "Night check")
        tick[0] = NOW.replace(hour=21)
        assert login(manager).is_success
        result = voice(manager, "Aaj ke overdue tasks batao", language="hinglish").json()
        assert task["id"] in [row["id"] for row in result["items"]]
        briefing = voice(manager, "Show today's briefing").json()
        assert briefing["intent"] == "briefing" and "overdue" in briefing["message"]
        assert manager.patch(f"{ROOT}/tasks/{task['id']}", json={"version": task["version"], "status": "completed"}).is_success
        assert task["id"] not in [row["id"] for row in voice(manager, "Show overdue tasks").json()["items"]]
        utc_day_before = {"version": task["version"] + 1, "status": "pending", "due_at": "2026-12-06T19:00:00Z"}
        assert manager.patch(f"{ROOT}/tasks/{task['id']}", json=utc_day_before).is_success
        assert current(snapshot(manager).json(), task["id"])["due_at"] == "2026-12-07T00:30:00+05:30"
        assert task["id"] in [row["id"] for row in voice(manager, "Show today's overdue tasks").json()["items"]]


def test_member_reports_issue_confirm_once_and_manager_resolves(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as other:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert enroll(other, invite(manager, "technical"), "technical-person").is_success
        first = voice(member, "Stage lighting mein problem hai, urgent issue report karo", language="hinglish")
        assert first.json()["kind"] == "clarify"
        proposal = voice(member, "The lights switch off during rehearsal", language="hinglish")
        assert proposal.json()["kind"] == "confirm"
        token = proposal.json()["draft"]["confirmation_id"]
        request_id = uuid4().hex
        for _ in range(2):
            assert voice(member, "Haan", confirmation=token, request_id=request_id, language="hinglish").json()["kind"] == "issue_reported"
        manager_view = snapshot(manager).json()
        assert len(manager_view["issues"]) == 1 and manager_view["unread_count"] == 1
        issue = manager_view["issues"][0]
        assert issue["priority"] == "urgent" and issue["reporter"] == "Crew-Person"
        assert not snapshot(other).json()["issues"]
        endpoint = f"{ROOT}/issues/{issue['id']}/resolve"
        assert member.post(endpoint).status_code == 403
        assert manager.post(endpoint).is_success
        assert snapshot(member).json()["issues"][0]["status"] == "resolved"
        assert {item["action"] for item in snapshot(manager).json()["activity"]} >= {"issue_reported", "issue_resolved"}
        forbidden = voice(member, "Report an urgent issue: Power; Panel failing; team: technical")
        assert confirm(member, forbidden).status_code == 403
        assert manager.post(ROOT + "/archive").is_success
        assert voice(member, "Report an urgent issue").status_code == 409


def test_phase_four_migration_preserves_existing_task_identity_and_status(tmp_path):
    source, destination = tmp_path / "source.sqlite3", tmp_path / "destination.sqlite3"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        for version, migration in enumerate(MIGRATIONS[:3], 1):
            migration(db, NOW, False)
            db.execute(f"PRAGMA user_version={version}")
        db.execute("UPDATE tasks SET deleted_at=created_at WHERE id=1")
        before = db.execute("SELECT id,status,completed_at,deleted_at,version FROM tasks ORDER BY id").fetchall()
    original = source.read_bytes()
    create_migrated_copy(source, destination, now=NOW)
    assert source.read_bytes() == original
    with closing(sqlite3.connect(destination)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT id,status,completed_at,deleted_at,version FROM tasks ORDER BY id").fetchall() == before
        assert db.execute("SELECT DISTINCT priority,in_progress FROM tasks").fetchall() == [("normal",0)]


def test_dashboard_and_voice_queries_use_read_transactions(environment):
    app, store, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        with store.connect(write=True):
            assert snapshot(manager).is_success
            assert voice(manager, "Show today's briefing").json()["intent"] == "briefing"
