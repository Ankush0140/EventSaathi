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
    def read_dashboard(db, event_id=LEGACY_EVENT_ID, *, team_id=None, user_id=None):
        event = db.execute("""
            SELECT name, venue, city, duration, event_date AS date, time_zone, status, category, description,
                   COALESCE(end_date, event_date) AS end_date
            FROM events WHERE id = ?
        """, (event_id,)).fetchone()
        tasks = Store.read_tasks(db, event_id, team_id=team_id, completion_user_id=user_id)
        activity = [dict(row) for row in db.execute("""
            SELECT activity.id, activity.action, activity.occurred_at, tasks.title,
                   tasks.assigned_team_id AS team
            FROM activity JOIN tasks ON tasks.event_id = activity.event_id AND tasks.id = activity.task_id
            WHERE activity.event_id = ? AND tasks.deleted_at IS NULL
              AND (? IS NULL OR tasks.assigned_team_id = ?)
              AND activity.action IN ('created', 'completed')
            ORDER BY activity.occurred_at DESC, activity.id DESC LIMIT 8
        """, (event_id, team_id, team_id))]
        _, itinerary = Store.read_itinerary(db, event_id, team_id=team_id)
        teams = [dict(row) for row in db.execute("""
            SELECT id, name, lead, role FROM teams WHERE event_id = ? ORDER BY rowid
        """, (event_id,))]
        return {"event": dict(event), "teams": teams, "itinerary": itinerary, "tasks": tasks, "activity": activity}

    @staticmethod
    def read_tasks(db, event_id=LEGACY_EVENT_ID, *, team_id=None, include_version=False, completion_user_id=None):
        rows = [dict(row) for row in db.execute("""
            SELECT id, title, assigned_team_id AS team, due_at, status, created_at, completed_at,
                   version, assignee_user_id
            FROM tasks WHERE event_id = ? AND deleted_at IS NULL
              AND (? IS NULL OR assigned_team_id = ?)
            ORDER BY status DESC, due_at, id
        """, (event_id, team_id, team_id))]
        for task in rows:
            if completion_user_id is not None:
                task["can_complete"] = task["status"] == "open" and task["assignee_user_id"] in (None, completion_user_id)
            if not include_version:
                task.pop("version")
                task.pop("assignee_user_id")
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
    def record_activity(db, event_id, task_id, action, occurred_at, *, actor_user_id=None):
        if not db.in_transaction:
            raise ValueError("Activity must be recorded with the task write.")
        db.execute("""
            INSERT INTO activity (event_id, sequence, task_id, actor_user_id, action, occurred_at)
            SELECT ?, COALESCE(MAX(sequence), 0) + 1, ?, ?, ?, ?
            FROM activity WHERE event_id = ?
        """, (event_id, task_id, actor_user_id, action, occurred_at, event_id))
