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
    def read_dashboard(db):
        event = db.execute("""
            SELECT name, venue, city, duration, event_date AS date, time_zone
            FROM events WHERE id = ?
        """, (LEGACY_EVENT_ID,)).fetchone()
        tasks = Store.read_tasks(db)
        activity = [dict(row) for row in db.execute("""
            SELECT activity.id, activity.action, activity.occurred_at, tasks.title,
                   tasks.assigned_team_id AS team
            FROM activity JOIN tasks ON tasks.event_id = activity.event_id AND tasks.id = activity.task_id
            WHERE activity.event_id = ? AND tasks.deleted_at IS NULL
              AND activity.action IN ('created', 'completed')
            ORDER BY activity.occurred_at DESC, activity.id DESC LIMIT 8
        """, (LEGACY_EVENT_ID,))]
        _, itinerary = Store.read_itinerary(db)
        teams = [dict(row) for row in db.execute("""
            SELECT id, name, lead, role FROM teams WHERE event_id = ? ORDER BY rowid
        """, (LEGACY_EVENT_ID,))]
        return {"event": dict(event), "teams": teams, "itinerary": itinerary, "tasks": tasks, "activity": activity}

    @staticmethod
    def read_tasks(db, *, include_version=False):
        version = ", version" if include_version else ""
        return [dict(row) for row in db.execute(f"""
            SELECT id, title, assigned_team_id AS team, due_at, status, created_at, completed_at{version}
            FROM tasks WHERE event_id = ? AND deleted_at IS NULL ORDER BY status DESC, due_at, id
        """, (LEGACY_EVENT_ID,))]

    @staticmethod
    def read_itinerary(db):
        day = db.execute("SELECT event_date FROM events WHERE id = ?", (LEGACY_EVENT_ID,)).fetchone()[0]
        itinerary = []
        for row in db.execute("""
            SELECT starts_at, title, team_id AS team
            FROM itinerary_items WHERE event_id = ? ORDER BY position
        """, (LEGACY_EVENT_ID,)):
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
