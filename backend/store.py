import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from .event import EVENT, IST, ITINERARY, TEAMS, demo_time, seed

SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    team TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'completed')),
    created_at TEXT NOT NULL,
    completed_at TEXT,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    action TEXT NOT NULL CHECK (action IN ('created', 'completed')),
    occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    session_id TEXT PRIMARY KEY,
    draft TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    session_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    response TEXT NOT NULL,
    PRIMARY KEY (session_id, request_id)
);
"""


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
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)
        with self.connect(write=True) as db:
            columns = {column["name"] for column in db.execute("PRAGMA table_info(tasks)")}
            if "deleted_at" not in columns:
                db.execute("ALTER TABLE tasks ADD COLUMN deleted_at TEXT")
            seed(db, now)

    def dashboard(self):
        with self.connect() as db:
            db.execute("BEGIN")
            return self.read_dashboard(db)

    @staticmethod
    def read_dashboard(db):
        tasks = Store.read_tasks(db)
        activity = [dict(row) for row in db.execute("""
            SELECT activity.id, activity.action, activity.occurred_at, tasks.title, tasks.team
            FROM activity JOIN tasks ON tasks.id = activity.task_id
            WHERE tasks.deleted_at IS NULL
            ORDER BY activity.occurred_at DESC, activity.id DESC LIMIT 8
        """)]
        day, itinerary = Store.read_itinerary(db)
        teams = [{key: value for key, value in team.items() if key not in {"aliases", "hindi"}} for team in TEAMS]
        return {"event": {**EVENT, "date": day, "time_zone": IST.key}, "teams": teams, "itinerary": itinerary,
                "tasks": tasks, "activity": activity}

    @staticmethod
    def read_tasks(db):
        return [dict(row) for row in db.execute("""
            SELECT id, title, team, due_at, status, created_at, completed_at
            FROM tasks WHERE deleted_at IS NULL ORDER BY status DESC, due_at, id
        """)]

    @staticmethod
    def read_itinerary(db):
        day = db.execute("SELECT value FROM metadata WHERE key = 'seed_date'").fetchone()[0]
        event_date = date.fromisoformat(day)
        itinerary = []
        for item in ITINERARY:
            hour, minute = map(int, item["time"].split(":"))
            itinerary.append({**item, "starts_at": demo_time(event_date, hour, minute).isoformat()})
        return day, itinerary
