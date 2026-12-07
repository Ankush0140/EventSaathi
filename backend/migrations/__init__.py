"""Numbered, transactional SQLite schema migrations."""

from datetime import date
from pathlib import Path
import sqlite3

from ..event import EVENT, IST, ITINERARY, LEGACY_EVENT_ID, TEAMS, demo_time, seed


ROUND2_SCHEMA = """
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


def execute_script(db, script):
    # executescript() implicitly commits an open sqlite3 transaction.
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete migration SQL")


def legacy_layout(db):
    objects = {(row[0], row[1]) for row in db.execute(
        "SELECT type, name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
    )}
    if not objects:
        return False
    expected = {"metadata", "tasks", "activity", "conversations", "receipts"}
    tables = {name for kind, name in objects if kind == "table"}
    if tables != expected:
        raise ValueError("Unrecognized unversioned database. Expected a Round 2 EventSaathi database.")
    return True


def migrate_event_ownership(db, now, legacy):
    if not legacy:
        execute_script(db, ROUND2_SCHEMA)
        seed(db, now)

    record = db.execute("SELECT value FROM metadata WHERE key = 'seed_date'").fetchone()
    if record is None:
        raise ValueError("Round 2 seed_date is missing. Restore or repair an isolated copy before migrating.")
    day = date.fromisoformat(record[0])
    columns = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
    deleted_at = "deleted_at" if "deleted_at" in columns else "NULL"

    db.execute("ALTER TABLE activity RENAME TO activity_r2")
    db.execute("ALTER TABLE tasks RENAME TO tasks_r2")
    execute_script(db, Path(__file__).with_name("0001_event_ownership.sql").read_text(encoding="utf-8"))

    event_id = LEGACY_EVENT_ID
    db.execute("""
        INSERT INTO events (id, name, venue, city, duration, event_date, time_zone)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (event_id, EVENT["name"], EVENT["venue"], EVENT["city"], EVENT["duration"],
          day.isoformat(), IST.key))
    for team in TEAMS:
        db.execute("""
            INSERT INTO teams (event_id, id, name, lead, role, hindi_name)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (event_id, team["id"], team["name"], team["lead"], team["role"], team["hindi"]))
        db.executemany(
            "INSERT INTO team_aliases (event_id, team_id, alias, alias_key) VALUES (?, ?, ?, ?)",
            ((event_id, team["id"], alias, alias.casefold()) for alias in team["aliases"]),
        )

    # Keep historical team keys even if they no longer appear in the demo catalogue.
    db.execute("""
        INSERT INTO teams (event_id, id, name)
        SELECT DISTINCT ?, old.team, old.team FROM tasks_r2 AS old
        WHERE NOT EXISTS (SELECT 1 FROM teams WHERE event_id = ? AND id = old.team)
    """, (event_id, event_id))

    for position, item in enumerate(ITINERARY, 1):
        hour, minute = map(int, item["time"].split(":"))
        db.execute("""
            INSERT INTO itinerary_items (event_id, position, title, starts_at, team_id)
            VALUES (?, ?, ?, ?, ?)
        """, (event_id, position, item["title"], demo_time(day, hour, minute).isoformat(), item["team"]))

    db.execute(f"""
        INSERT INTO tasks (id, event_id, title, assigned_team_id, due_at, status, created_at, completed_at, deleted_at)
        SELECT id, ?, title, team, due_at, status, created_at, completed_at, {deleted_at}
        FROM tasks_r2
    """, (event_id,))
    db.execute("""
        INSERT INTO activity (id, event_id, task_id, sequence, action, occurred_at)
        SELECT id, ?, task_id, ROW_NUMBER() OVER (ORDER BY id), action, occurred_at
        FROM activity_r2
    """, (event_id,))
    db.execute("DROP TABLE activity_r2")
    db.execute("DROP TABLE tasks_r2")
    # Old pending confirmations have no task version. A fresh instruction replaces them.
    db.execute("DELETE FROM conversations")


def migrate_authentication(db, _now, _legacy):
    execute_script(db, Path(__file__).with_name("0002_authentication.sql").read_text(encoding="utf-8"))


def migrate_event_management(db, _now, _legacy):
    execute_script(db, Path(__file__).with_name("0003_event_management.sql").read_text(encoding="utf-8"))


def migrate_coordination(db, _now, _legacy):
    execute_script(db, Path(__file__).with_name("0004_task_coordination.sql").read_text(encoding="utf-8"))


MIGRATIONS = (migrate_event_ownership, migrate_authentication, migrate_event_management, migrate_coordination)
LATEST_VERSION = len(MIGRATIONS)


def migration_state(db, allow_legacy):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > LATEST_VERSION:
        raise ValueError(f"Database schema version {version} is newer than this application.")
    legacy = version == 0 and legacy_layout(db)
    if legacy and not allow_legacy:
        raise ValueError("Round 2 database left untouched. Run python -m backend.migrate SOURCE DESTINATION "
                         "and start EventSaathi with EVENTSAATHI_DB pointing to the migrated copy.")
    if 0 < version < LATEST_VERSION and not allow_legacy:
        raise ValueError(f"Schema version {version} database left untouched. "
                         "Run python -m backend.migrate SOURCE DESTINATION and use the copy.")
    return version, legacy


def migrate(db, now, *, allow_legacy=False):
    """Apply outstanding versions atomically on a fresh DB or an explicitly staged copy."""
    if db.in_transaction:
        raise ValueError("Migrations require a dedicated SQLite connection outside a transaction.")
    db.execute("PRAGMA foreign_keys = ON")
    version, _ = migration_state(db, allow_legacy)
    if version == LATEST_VERSION:
        return version
    with db:
        db.execute("BEGIN IMMEDIATE")
        version, legacy = migration_state(db, allow_legacy)
        for number, migration in enumerate(MIGRATIONS[version:], version + 1):
            migration(db, now, legacy)
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError(f"Foreign key validation failed for schema version {number}.")
            db.execute(f"PRAGMA user_version = {number}")
    return LATEST_VERSION
