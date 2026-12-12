import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from .event import LEGACY_EVENT_ID
from .migrations import migrate, migration_state


class Store:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def initialize(self, now):
        if self.path.exists():
            uri = self.path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as db:
                migration_state(db, allow_legacy=False)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            migrate(db, now)
            db.execute("PRAGMA journal_mode = WAL")

    def dashboard(self):
        with self.connect() as db:
            db.execute("BEGIN")
            return self.read_dashboard(db)

    @staticmethod
    def read_dashboard(db, event_id=LEGACY_EVENT_ID, *, team_id=None, user_id=None, viewer_id=None):
        event = db.execute("""
            SELECT name, venue, city, duration, event_date AS date, time_zone, status, category, description,
                   COALESCE(end_date, event_date) AS end_date
            FROM events WHERE id = ?
        """, (event_id,)).fetchone()
        tasks = Store.read_tasks(db, event_id, team_id=team_id, completion_user_id=user_id, include_version=viewer_id is not None)
        activity = [dict(row) for row in db.execute("""
            SELECT activity.id, COALESCE(activity.detail,activity.action) AS action, activity.occurred_at, tasks.title,
                   tasks.assigned_team_id AS team, users.display_name AS actor
            FROM activity JOIN tasks ON tasks.event_id = activity.event_id AND tasks.id = activity.task_id
            LEFT JOIN users ON users.id = activity.actor_user_id
            WHERE activity.event_id = ? AND (? IS NULL OR (tasks.assigned_team_id = ? AND tasks.deleted_at IS NULL))
            ORDER BY activity.occurred_at DESC, activity.id DESC LIMIT 8
        """, (event_id, team_id, team_id))]
        _, itinerary = Store.read_itinerary(db, event_id, team_id=team_id)
        teams = [dict(row) for row in db.execute("""
            SELECT id, name, lead, role FROM teams WHERE event_id = ? ORDER BY rowid
        """, (event_id,))]
        snapshot = {"event": dict(event), "teams": teams, "itinerary": itinerary, "tasks": tasks, "activity": activity}
        if viewer_id is not None:
            snapshot.update(Store.coordination_snapshot(db, event_id, viewer_id, team_id))
            issue_activity = []
            for issue in snapshot["issues"]:
                issue_activity.append({"id": f'issue-{issue["id"]}', "title": issue["title"],
                                       "action": "issue_reported", "actor": issue["reporter"],
                                       "team": issue["team_id"], "occurred_at": issue["created_at"]})
                if issue["resolved_at"]:
                    issue_activity.append({"id": f'issue-resolved-{issue["id"]}', "title": issue["title"],
                                           "action": "issue_resolved", "actor": issue["resolver"],
                                           "team": issue["team_id"], "occurred_at": issue["resolved_at"]})
            snapshot["activity"] = sorted([*activity, *issue_activity],
                                          key=lambda item: item["occurred_at"], reverse=True)[:8]
        return snapshot

    @staticmethod
    def coordination_snapshot(db, event_id, viewer_id, team_id):
        alerts = [dict(row) for row in db.execute("""
            SELECT id,message,created_at,read_at FROM notifications WHERE event_id=? AND user_id=?
            ORDER BY read_at IS NOT NULL,created_at DESC,id DESC LIMIT 50
        """, (event_id,viewer_id))]
        unread = db.execute("SELECT COUNT(*) FROM notifications WHERE event_id=? AND user_id=? AND read_at IS NULL",
                            (event_id,viewer_id)).fetchone()[0]
        issues = Store.read_issues(db, event_id, viewer_id, team_id)
        members = [dict(row) for row in db.execute("""
            SELECT u.id,u.display_name,m.team_id FROM event_memberships m JOIN users u ON u.id=m.user_id
            WHERE m.event_id=? AND m.role='member' AND m.revoked_at IS NULL AND u.disabled_at IS NULL
            ORDER BY u.display_name,u.id
        """, (event_id,))] if team_id is None else []
        return {"notifications": alerts, "unread_count": unread, "issues": issues, "available_assignees": members}

    @staticmethod
    def read_issues(db, event_id, viewer_id, team_id):
        return [dict(row) for row in db.execute("""
            SELECT i.id,i.title,i.description,i.team_id,i.priority,i.status,i.created_at,i.resolved_at,
                   reporter.display_name AS reporter,resolver.display_name AS resolver
            FROM issues i JOIN users reporter ON reporter.id=i.reporter_user_id
            LEFT JOIN users resolver ON resolver.id=i.resolved_by
            WHERE i.event_id=? AND (? IS NULL OR i.reporter_user_id=? OR i.team_id=?)
            ORDER BY i.status='resolved',i.created_at DESC,i.id DESC
        """, (event_id,team_id,viewer_id,team_id))]

    @staticmethod
    def read_tasks(db, event_id=LEGACY_EVENT_ID, *, team_id=None, include_version=False, completion_user_id=None):
        rows = [dict(row) for row in db.execute("""
            SELECT tasks.id, title, assigned_team_id AS team, due_at,
                   CASE WHEN in_progress=1 THEN 'in_progress' ELSE status END AS status,
                   priority, tasks.created_at, completed_at, version, assignee_user_id, users.display_name AS assignee_name
            FROM tasks LEFT JOIN users ON users.id=tasks.assignee_user_id
            WHERE event_id = ? AND deleted_at IS NULL
              AND (? IS NULL OR assigned_team_id = ?)
            ORDER BY tasks.status DESC, due_at, tasks.id
        """, (event_id, team_id, team_id))]
        for task in rows:
            if completion_user_id is not None:
                task["can_complete"] = task["status"] != "completed" and task["assignee_user_id"] in (None, completion_user_id)
            if not include_version:
                task.pop("version")
                task.pop("assignee_user_id")
                task.pop("assignee_name")
                task.pop("priority")
        return rows

    @staticmethod
    def team_catalog(db, event_id):
        teams = {row["id"]: {**dict(row), "aliases": []} for row in db.execute("""
            SELECT id, name, hindi_name AS hindi FROM teams WHERE event_id = ?
        """, (event_id,))}
        for row in db.execute("SELECT team_id, alias FROM team_aliases WHERE event_id = ? ORDER BY alias_key", (event_id,)):
            teams[row["team_id"]]["aliases"].append(row["alias"])
        return teams

    @staticmethod
    def read_itinerary(db, event_id=LEGACY_EVENT_ID, *, team_id=None):
        day = db.execute("SELECT event_date FROM events WHERE id = ?", (event_id,)).fetchone()[0]
        itinerary = []
        for row in db.execute("""
            SELECT position AS id, starts_at, ends_at, title, location, notes, team_id AS team
            FROM itinerary_items WHERE event_id = ? AND removed_at IS NULL
              AND (? IS NULL OR team_id = ?) ORDER BY starts_at, position
        """, (event_id, team_id, team_id)):
            start = datetime.fromisoformat(row["starts_at"])
            itinerary.append({"time": start.strftime("%H:%M"), **dict(row)})
        return day, itinerary

    @staticmethod
    def record_activity(db, event_id, task_id, action, occurred_at, *, actor_user_id=None, detail=None):
        if not db.in_transaction:
            raise ValueError("Activity must be recorded with the task write.")
        db.execute("""
            INSERT INTO activity (event_id, sequence, task_id, actor_user_id, action, occurred_at, detail)
            SELECT ?, COALESCE(MAX(sequence), 0) + 1, ?, ?, ?, ?, ?
            FROM activity WHERE event_id = ?
        """, (event_id, task_id, actor_user_id, action, occurred_at, detail, event_id))
