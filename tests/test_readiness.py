from datetime import timedelta, timezone

import pytest

from backend.readiness import calculate_readiness
from test_auth import NOW, browser, confirm, create_task, enroll, environment, invite, login, voice
from test_coordination import current, snapshot
from test_events import event, templates


def task(status="open", *, due=NOW, priority="urgent"):
    return {"status": status, "priority": priority, "due_at": due.isoformat()}


def issue(status="open", *, priority="urgent"):
    return {"status": status, "priority": priority, "team_id": "production"}


@pytest.mark.parametrize("tasks,issues,expected", [
    ([], [], ("not_assessed", 0, 0, 0, 0, None)),
    ([task(priority="high")], [], ("not_assessed", 0, 0, 0, 0, None)),
    ([task("completed", due=NOW-timedelta(days=1))], [], ("ready", 1, 1, 0, 0, 100)),
    ([task("in_progress")], [], ("in_progress", 1, 0, 0, 0, 0)),
    ([task(due=NOW+timedelta(seconds=1))], [], ("in_progress", 1, 0, 0, 0, 0)),
    ([task(due=NOW.astimezone(timezone.utc))], [], ("in_progress", 1, 0, 0, 0, 0)),
    ([task(due=NOW-timedelta(microseconds=1))], [], ("needs_attention", 1, 0, 1, 0, 0)),
    ([], [issue()], ("needs_attention", 0, 0, 0, 1, None)),
    ([], [issue("resolved")], ("not_assessed", 0, 0, 0, 0, None)),
    ([task("completed")], [issue(priority="high")], ("ready", 1, 1, 0, 0, 100)),
    ([task("completed")], [issue()], ("needs_attention", 1, 1, 0, 1, 100)),
    ([task("completed"), task(), task()], [], ("in_progress", 3, 1, 0, 0, 33)),
    ([task("completed"), task("completed"), task()], [], ("in_progress", 3, 2, 0, 0, 67)),
    ([task("completed")] + [task()] * 7, [], ("in_progress", 8, 1, 0, 0, 13)),
])
def test_readiness_precedence_counts_and_rounding(tasks, issues, expected):
    status, total, completed, overdue, urgent, percent = expected
    assert calculate_readiness(tasks, issues, team_id=None, now=NOW) == {
        "scope": "event",
        "status": status,
        "critical_total": total,
        "critical_completed": completed,
        "critical_pending": total - completed,
        "critical_overdue": overdue,
        "urgent_open_issues": urgent,
        "critical_progress_percent": percent,
    }


def test_ist_midnight_uses_instants_not_calendar_dates():
    midnight = NOW.replace(hour=0, minute=0, second=0)
    due = (midnight - timedelta(microseconds=1)).astimezone(timezone.utc)
    tasks = [task(due=due)]
    assert calculate_readiness(tasks, [], team_id=None, now=due)["critical_overdue"] == 0
    assert calculate_readiness(tasks, [], team_id=None, now=midnight)["critical_overdue"] == 1


def change_task(manager, task_row, **changes):
    response = manager.patch(f"/api/events/1/tasks/{task_row['id']}",
                             json={"version": task_row["version"], **changes})
    assert response.is_success, response.text
    return {**task_row, "version": response.json()["version"]}


def test_dashboard_etag_changes_only_when_deadline_crosses(environment):
    app, _, tick, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        created = create_task(manager)
        deadline = NOW + timedelta(minutes=2)
        change_task(manager, created, priority="urgent", due_at=deadline.isoformat())
        before = snapshot(manager)
        tag = before.headers["etag"]
        assert set(before.json()) == {"event", "teams", "itinerary", "tasks", "activity",
                                      "notifications", "unread_count", "issues", "available_assignees", "readiness"}
        assert before.json()["readiness"]["status"] == "in_progress"
        tick[0] = deadline
        assert snapshot(manager, tag=tag).status_code == 304
        tick[0] += timedelta(microseconds=1)
        after = snapshot(manager, tag=tag)
        assert after.status_code == 200
        assert after.headers["etag"] != tag
        assert after.json()["readiness"]["critical_overdue"] == 1
        assert after.json()["readiness"]["status"] == "needs_attention"
        tick[0] += timedelta(seconds=1)
        assert snapshot(manager, tag=after.headers["etag"]).status_code == 304


def test_completion_reopening_and_soft_deletion_update_readiness(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        critical = change_task(manager, create_task(manager), priority="urgent")
        before = snapshot(manager)
        completed = confirm(member, voice(member, f"Complete task #{critical['id']}"))
        assert completed.json()["kind"] == "completed"
        assert completed.json()["dashboard"]["readiness"]["status"] == "ready"
        after = snapshot(manager, tag=before.headers["etag"])
        assert after.status_code == 200
        assert after.json()["readiness"]["critical_completed"] == 1
        reopened = change_task(manager, current(after.json(), critical["id"]), status="pending")
        assert snapshot(manager).json()["readiness"]["critical_pending"] == 1
        assert manager.delete(f"/api/events/1/tasks/{reopened['id']}?version={reopened['version']}").is_success
        final = snapshot(manager).json()
        assert all(row["id"] != reopened["id"] for row in final["tasks"])
        assert final["readiness"]["status"] == "not_assessed"


def test_readiness_respects_team_roles_cross_event_and_issue_visibility(environment):
    app, store, _, manager_id = environment
    with browser(app) as manager, browser(app) as member, browser(app) as guest:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        member_id = member.get("/api/auth/session").json()["user"]["id"]
        change_task(manager, create_task(manager, "Visible safety check"), priority="urgent", status="completed")
        other_event = event(manager)
        templates(manager, other_event)

        before = snapshot(member)
        member_tag = before.headers["etag"]
        with store.connect(write=True) as db:
            db.execute(
                "INSERT INTO tasks(event_id,title,assigned_team_id,priority,due_at,status,created_at) VALUES(?,?,?,?,?,?,?)",
                (1, "Private lighting concern", "technical", "urgent", NOW.isoformat(), "open", NOW.isoformat()),
            )
            db.executemany(
                "INSERT INTO issues(event_id,reporter_user_id,team_id,title,description,priority,created_at) "
                "VALUES(?,?,?,?,?,'urgent',?)",
                [(1, manager_id, "technical", "Other team issue", "Hidden", NOW.isoformat()),
                 (other_event, manager_id, "production", "Other event issue", "Hidden", NOW.isoformat())],
            )

        assert snapshot(member, tag=member_tag).status_code == 304
        assert snapshot(member, other_event).status_code == 404
        assert snapshot(guest).status_code == 401
        assert snapshot(manager, other_event).json()["readiness"]["urgent_open_issues"] == 1
        whole = snapshot(manager).json()["readiness"]
        assert (whole["scope"], whole["critical_total"], whole["urgent_open_issues"]) == ("event", 2, 1)
        assert before.json()["readiness"] == calculate_readiness(
            [task("completed")], [], team_id="production", now=NOW,
        )

        with store.connect(write=True) as db:
            db.executemany(
                "INSERT INTO issues(event_id,reporter_user_id,team_id,title,description,priority,created_at) "
                "VALUES(1,?,?,?,?,'urgent',?)",
                [(member_id, None, "Own untagged issue", "Still visible", NOW.isoformat()),
                 (manager_id, "production", "Team issue", "Visible", NOW.isoformat())],
            )
        visible = snapshot(member)
        data = visible.json()
        issues = {row["title"]: row["id"] for row in data["issues"]}
        assert set(issues) == {"Own untagged issue", "Team issue"}
        assert all(row["title"] != "Private lighting concern" for row in data["tasks"])
        assert data["readiness"]["critical_total"] == 1
        assert data["readiness"]["urgent_open_issues"] == 1
        assert data["readiness"]["status"] == "needs_attention"
        assert manager.post(f"/api/events/1/issues/{issues['Team issue']}/resolve").is_success
        updated = snapshot(member, tag=visible.headers["etag"])
        assert updated.status_code == 200
        assert updated.json()["readiness"]["status"] == "ready"
        assert updated.json()["readiness"]["urgent_open_issues"] == 0

        assert manager.post("/api/events/1/archive").is_success
        assert snapshot(member).json()["readiness"]["status"] == "ready"
        visible_task = current(snapshot(manager).json(), data["tasks"][-1]["id"])
        assert manager.patch(f"/api/events/1/tasks/{visible_task['id']}",
                             json={"version": visible_task["version"], "priority": "normal"}).status_code == 409
