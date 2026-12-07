from contextlib import closing
from datetime import datetime
import json
import sqlite3

import pytest
from conftest import authorized_client

from backend.event import IST, ITINERARY, LEGACY_EVENT_ID, TEAMS, seed
from backend.migrate import create_migrated_copy
from backend.migrations import LATEST_VERSION, ROUND2_SCHEMA, migrate
from backend.store import Store

NOW = datetime(2026, 12, 7, 11, 0, tzinfo=IST)
STAMP = NOW.isoformat()


@pytest.fixture
def legacy_path(tmp_path):
    path = tmp_path / "round2.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(ROUND2_SCHEMA)
        seed(db, NOW)
        db.execute("UPDATE tasks SET deleted_at = ? WHERE id = 2", (STAMP,))
        db.execute("""
            INSERT INTO tasks (id, title, team, due_at, status, created_at, completed_at)
            VALUES (41, 'Custom historical task', 'custom-team', ?, 'completed', ?, ?)
        """, (STAMP, STAMP, STAMP))
        db.execute("INSERT INTO activity VALUES (50, 41, 'completed', ?)", (STAMP,))
        draft = json.dumps({"phase": "awaiting_confirmation", "operation": "delete", "task_id": 1})
        db.execute("INSERT INTO conversations VALUES ('legacy-session', ?)", (draft,))
        db.execute("INSERT INTO receipts VALUES ('legacy-session', 'legacy-request', ?)",
                   (json.dumps({"kind": "info", "message": "Handled earlier", "draft": None}),))
    return path


@pytest.fixture
def fresh_store(tmp_path):
    store = Store(tmp_path / "fresh.sqlite3")
    store.initialize(NOW)
    return store


def test_fresh_database_has_versioned_event_catalog_and_compatible_dashboard(fresh_store):
    with fresh_store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == LATEST_VERSION
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM team_aliases").fetchone()[0] == sum(len(t["aliases"]) for t in TEAMS)
        tasks = db.execute("SELECT event_id, version, assignee_user_id FROM tasks").fetchall()
        assert [tuple(row) for row in tasks] == [(LEGACY_EVENT_ID, 1, None)] * 6
        sequences = db.execute("SELECT sequence FROM activity ORDER BY sequence").fetchall()
        assert [row[0] for row in sequences] == list(range(1, len(sequences) + 1))

    dashboard = fresh_store.dashboard()
    assert dashboard["event"]["time_zone"] == "Asia/Kolkata"
    assert dashboard["event"]["date"] == NOW.date().isoformat()
    assert [item["time"] for item in dashboard["itinerary"]] == [item["time"] for item in ITINERARY]
    assert [team["id"] for team in dashboard["teams"]] == [team["id"] for team in TEAMS]
    assert dashboard["tasks"][0].keys() == {
        "id", "title", "team", "due_at", "status", "created_at", "completed_at",
    }


def test_migration_preserves_tasks_activity_and_original_database(legacy_path, tmp_path):
    original_bytes = legacy_path.read_bytes()
    target = create_migrated_copy(legacy_path, tmp_path / "migrated.sqlite3", now=NOW)
    with closing(sqlite3.connect(legacy_path)) as original, closing(sqlite3.connect(target)) as new:
        legacy = original.execute("""
            SELECT id, title, team, due_at, status, created_at, completed_at, deleted_at FROM tasks ORDER BY id
        """).fetchall()
        copied = new.execute("""
            SELECT id, title, assigned_team_id, due_at, status, created_at, completed_at, deleted_at
            FROM tasks ORDER BY id
        """).fetchall()
        assert copied == legacy
        assert new.execute("SELECT DISTINCT event_id, version, assignee_user_id FROM tasks").fetchall() == [
            (LEGACY_EVENT_ID, 1, None),
        ]
        old_activity = original.execute("SELECT * FROM activity ORDER BY id").fetchall()
        assert new.execute("SELECT id, task_id, action, occurred_at FROM activity ORDER BY id").fetchall() == old_activity
        assert new.execute("SELECT actor_user_id, event_id, sequence FROM activity ORDER BY id").fetchall() == [
            (None, LEGACY_EVENT_ID, i) for i in range(1, len(old_activity) + 1)
        ]
        assert new.execute("SELECT * FROM conversations").fetchall() == []
        assert new.execute("SELECT * FROM receipts").fetchall() == original.execute("SELECT * FROM receipts").fetchall()
        assert new.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert new.execute("PRAGMA foreign_key_check").fetchall() == []
        assert original.execute("PRAGMA user_version").fetchone()[0] == 0
    assert legacy_path.read_bytes() == original_bytes

    with authorized_client(target, lambda: NOW) as client:
        dashboard = client.get("/api/dashboard").json()
        assert 2 not in {task["id"] for task in dashboard["tasks"]}
        assert next(task for task in dashboard["tasks"] if task["id"] == 41)["team"] == "custom-team"


def test_application_refuses_in_place_legacy_migration(legacy_path):
    before = legacy_path.read_bytes()
    with pytest.raises(ValueError, match="Round 2 database left untouched"):
        Store(legacy_path).initialize(NOW)
    assert legacy_path.read_bytes() == before


def test_migrations_can_run_again_without_reseeding_or_rewriting(tmp_path, legacy_path):
    target = create_migrated_copy(legacy_path, tmp_path / "migrated.sqlite3", now=NOW)
    with closing(sqlite3.connect(target)) as db:
        before = list(db.iterdump())
        assert migrate(db, NOW.replace(day=8)) == LATEST_VERSION
        assert migrate(db, NOW.replace(day=9)) == LATEST_VERSION
        assert list(db.iterdump()) == before
    assert not (tmp_path / "migrated.sqlite3-wal").exists()


def test_version_and_sequence_advance_for_existing_voice_actions(fresh_store):
    with authorized_client(fresh_store.path, lambda: NOW) as client:
        confirmation = None

        def turn(text, count):
            nonlocal confirmation
            response = client.post("/api/conversation", json={
                "session_id": "phase-one-version-test",
                "request_id": f"phase-one-turn-{count}",
                "text": text,
                "language": "en",
                "confirmation_id": confirmation if text == "Yes" else None,
            })
            assert response.status_code == 200
            result = response.json()
            confirmation = (result.get("draft") or {}).get("confirmation_id")
            return result["kind"]

        operations = [
            ("Edit task one", "clarify"),
            ("Rename to sound check for the rehearsal", "confirm"),
            ("Yes", "edited"),
            ("Mark task one as complete", "confirm"),
            ("Yes", "completed"),
            ("Delete task one", "confirm"),
            ("Yes", "deleted"),
        ]
        for count, (text, expected) in enumerate(operations):
            assert turn(text, count) == expected

    with fresh_store.connect() as db:
        task = db.execute("SELECT version, status, deleted_at FROM tasks WHERE id = 1").fetchone()
        assert tuple(task) == (4, "completed", STAMP)
        rows = db.execute("SELECT action, sequence FROM activity WHERE task_id = 1 ORDER BY sequence").fetchall()
        assert [tuple(row) for row in rows] == [("created", 1), ("edited", 10), ("completed", 11), ("deleted", 12)]


def test_multiple_events_enforce_team_ownership_and_activity_scope(fresh_store):
    with fresh_store.connect(write=True) as db:
        db.execute("INSERT INTO events (id,name,venue,city,duration,event_date,time_zone) VALUES (2, 'Second show', 'Hall', 'Pune', '1 day', '2026-12-07', 'Asia/Kolkata')")
        db.executemany("INSERT INTO teams (event_id,id,name) VALUES (2,?,?)",
                       [("production", "Production"), ("remote-only", "Remote only")])
        db.executemany("INSERT INTO users (id, username, display_name, password_hash) VALUES (?,?,?,?)",
                       [(i, f"account{i}", f"Account {i}", "test-only-hash") for i in range(1, 4)])
        membership = "INSERT INTO event_memberships (event_id,user_id,role,team_id) VALUES (?, ?, 'member', ?)"
        db.executemany(membership, [(1, 1, "production"), (2, 2, "production"), (1, 3, "technical")])
        insert_task = """
            INSERT INTO tasks (id,event_id,title,assigned_team_id,assignee_user_id,due_at,status,created_at)
            VALUES (?, ?, 'Team task', ?, ?, ?, 'open', ?)
        """
        db.execute(insert_task, (20, 1, "production", 1, STAMP, STAMP))
        db.execute(insert_task, (21, 2, "production", 2, STAMP, STAMP))
        Store.record_activity(db, 2, 21, "created", STAMP, actor_user_id=2)
        assert tuple(db.execute("SELECT event_id, sequence FROM activity WHERE task_id = 21").fetchone()) == (2, 1)

        invalid_rows = [
            (insert_task, (22, 1, "remote-only", None, STAMP, STAMP)),
            (insert_task, (22, 1, "production", 2, STAMP, STAMP)),
            (insert_task, (22, 1, "production", 3, STAMP, STAMP)),
            (membership, (1, 2, "remote-only")),
            ("INSERT INTO itinerary_items (event_id,position,title,starts_at,team_id) VALUES (2, 1, 'Wrong event team', ?, 'technical')", (STAMP,)),
            ("INSERT INTO team_aliases VALUES (2, 'technical', 'Tech', 'tech')", ()),
            ("INSERT INTO team_aliases VALUES (1, 'technical', 'Production', 'production')", ()),
            ("INSERT INTO auth_sessions VALUES (?,99,?,?,NULL)", ("0" * 64, STAMP, STAMP)),
            ("INSERT INTO activity (event_id,task_id,sequence,action,occurred_at) VALUES (2,21,1,'edited',?)",
             (STAMP,)),
            ("UPDATE tasks SET version = 0 WHERE id = 21", ()),
        ]
        for query, params in invalid_rows:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(query, params)
        with pytest.raises(sqlite3.IntegrityError):
            Store.record_activity(db, 2, 20, "edited", STAMP, actor_user_id=2)
        with pytest.raises(sqlite3.IntegrityError):
            Store.record_activity(db, 2, 21, "edited", STAMP, actor_user_id=1)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []

    assert {20, 21} & {task["id"] for task in fresh_store.dashboard()["tasks"]} == {20}


def test_invalid_legacy_data_rolls_back_ddl_and_never_publishes_copy(legacy_path, tmp_path):
    isolated = tmp_path / "invalid-round2.sqlite3"
    isolated.write_bytes(legacy_path.read_bytes())
    with closing(sqlite3.connect(isolated)) as db:
        with db:
            db.execute("INSERT INTO activity VALUES (51, 999, 'created', ?)", (STAMP,))
        before = list(db.iterdump())
        with pytest.raises(sqlite3.IntegrityError):
            migrate(db, NOW, allow_legacy=True)
        assert list(db.iterdump()) == before
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
    bad_before = isolated.read_bytes()
    destination = tmp_path / "not-published.sqlite3"
    with pytest.raises(sqlite3.IntegrityError):
        create_migrated_copy(isolated, destination, now=NOW)
    assert isolated.read_bytes() == bad_before
    assert not destination.exists()
    assert not list(tmp_path.glob(".eventsaathi-migration-*"))


def test_no_clobber_and_original_remains_usable_for_rollback(legacy_path, tmp_path):
    before = legacy_path.read_bytes()
    with pytest.raises(FileExistsError):
        create_migrated_copy(legacy_path, legacy_path, now=NOW)
    target = create_migrated_copy(legacy_path, tmp_path / "migrated.sqlite3", now=NOW)
    migrated = target.read_bytes()
    with pytest.raises(FileExistsError):
        create_migrated_copy(legacy_path, target, now=NOW)
    assert target.read_bytes() == migrated
    assert legacy_path.read_bytes() == before
    rollback = tmp_path / "round2-rollback-copy.sqlite3"
    rollback.write_bytes(before)
    with closing(sqlite3.connect(rollback)) as db, db:
        db.execute("UPDATE tasks SET title = 'Round 2 still works' WHERE id = 1")
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 7


def test_backup_reads_committed_rows_from_a_wal_source(legacy_path, tmp_path):
    with closing(sqlite3.connect(legacy_path)) as original:
        original.execute("PRAGMA journal_mode = WAL")
        original.execute("PRAGMA wal_autocheckpoint = 0")
        with original:
            original.execute("UPDATE tasks SET title = 'Present in WAL' WHERE id = 1")
        assert (tmp_path / "round2.sqlite3-wal").stat().st_size > 0
        target = create_migrated_copy(legacy_path, tmp_path / "from-wal.sqlite3", now=NOW)
        assert original.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    with closing(sqlite3.connect(target)) as copy:
        assert copy.execute("SELECT title FROM tasks WHERE id = 1").fetchone()[0] == "Present in WAL"
        assert copy.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
