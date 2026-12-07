from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
from uuid import uuid4

import pytest
from conftest import authorized_client

from backend.event import IST
from backend.parser import is_confirmation, words

NOW = datetime(2026, 6, 1, 11, 0, tzinfo=IST)
AMBIGUOUS_COMMAND = "Stage decoration 5 baje tak complete karna hai, production team ko assign karo."
COMMAND = AMBIGUOUS_COMMAND.replace("5 baje", "shaam ke 5 baje")
SESSION = "eventsaathi-test-session"


@pytest.fixture
def client(tmp_path):
    with authorized_client(tmp_path / "test.sqlite3", lambda: NOW) as session:
        yield session


def turn(client, text, *, session=SESSION, request_id=None, language="en", replace=False, confirmation_id=None):
    request_id = request_id or uuid4().hex
    if confirmation_id is None and is_confirmation(words(text)):
        confirmation_id = client.voice_requests.setdefault((session, request_id), client.confirmations.get(session))
    response = client.post("/api/conversation", json={
        "session_id": session, "request_id": request_id,
        "text": text, "language": language, "replace": replace, "confirmation_id": confirmation_id,
    })
    assert response.status_code == 200, response.text
    data = response.json()
    if data["draft"] and data["draft"].get("confirmation_id"):
        client.confirmations[session] = data["draft"]["confirmation_id"]
    else:
        client.confirmations.pop(session, None)
    return data


def dashboard(client):
    return client.get("/api/dashboard").json()


@pytest.mark.parametrize("command,language,title,team,expected", [
    (COMMAND, "hinglish", "Stage decoration", "production", "2026-06-01T17:00:00+05:30"),
    ("Assign print direction signs to the logistics team by 4:15 PM tomorrow",
     "en", "print direction signs", "logistics", "2026-06-02T16:15:00+05:30"),
    ("मंच की सजावट शाम ५ बजे तक पूरा करना है, प्रोडक्शन टीम को सौंप दो।",
     "hi", "मंच की सजावट", "production", "2026-06-01T17:00:00+05:30"),
    ("स्टेज डेकोरेशन शाम के पाँच बजे तक कम्प्लीट करना है, प्रोडक्शन टीम को असाइन करो।",
     "hinglish", "स्टेज डेकोरेशन", "production", "2026-06-01T17:00:00+05:30"),
    ("Assign brief the hosts to hospitality by 7 AM", "en", "brief the hosts",
     "hospitality", "2026-06-01T07:00:00+05:30"),
])
def test_parses_readback_and_creates_after_confirmation(client, command, language, title, team, expected):
    before = len(dashboard(client)["tasks"])
    readback = turn(client, command, language=language)
    assert readback["kind"] == "confirm"
    assert readback["draft"]["title"] == title
    assert readback["draft"]["team"] == team
    assert readback["draft"]["due_at"] == expected
    assert len(dashboard(client)["tasks"]) == before

    yes = {"en": "yes", "hi": "हाँ", "hinglish": "haan"}[language]
    assert turn(client, yes, language=language)["kind"] == "created"
    saved = dashboard(client)
    assert len(saved["tasks"]) == before + 1
    created = next(task for task in saved["tasks"] if task["title"] == title)
    assert (created["team"], created["due_at"], created["status"]) == (team, expected, "open")
    assert saved["activity"][0]["action"] == "created"


def test_clarifies_missing_team_and_time_without_creating(client):
    result = turn(client, "Create a task to Print green room signs")
    assert result["kind"] == "clarify"
    assert "responsible team" in result["message"] and "deadline" in result["message"]
    assert turn(client, "yes")["kind"] == "clarify"
    assert len(dashboard(client)["tasks"]) == 6
    assert turn(client, "production team")["kind"] == "clarify"
    result = turn(client, "5 PM")
    assert result["kind"] == "confirm"
    assert result["draft"]["title"] == "Print green room signs"
    assert result["draft"]["team"] == "production"
    assert turn(client, "haan")["kind"] == "created"


def test_missing_title_and_invalid_deadline(client):
    result = turn(client, "Assign to Production by 27:00")
    assert result["kind"] == "clarify"
    assert "task name" in result["message"] and "deadline" in result["message"]
    assert len(dashboard(client)["tasks"]) == 6


def test_completion_requires_confirmation(client):
    assert turn(client, "Mark sound check on main stage as completed")["kind"] == "confirm"
    assert next(task for task in dashboard(client)["tasks"] if task["id"] == 1)["status"] == "open"
    assert turn(client, "haan")["kind"] == "completed"
    saved = dashboard(client)
    task = next(task for task in saved["tasks"] if task["id"] == 1)
    assert task["status"] == "completed"
    assert task["completed_at"] == NOW.isoformat()
    assert saved["activity"][0]["action"] == "completed"
    assert turn(client, "Sound check on main stage is done")["kind"] == "info"


def test_cancellation_and_session_isolation(client):
    assert turn(client, COMMAND)["kind"] == "confirm"
    assert turn(client, "yes", session="a-different-session")["kind"] == "info"
    assert turn(client, "nahi")["kind"] == "cancelled"
    assert turn(client, "yes")["kind"] == "info"
    assert len(dashboard(client)["tasks"]) == 6


def test_edit_replaces_draft_and_allows_typed_confirmation(client):
    assert turn(client, COMMAND)["kind"] == "confirm"
    updated = turn(client, COMMAND.replace("5 baje", "6 baje"), replace=True)
    assert updated["draft"]["due_at"].endswith("18:00:00+05:30")
    assert turn(client, "yes", replace=True)["kind"] == "created"
    assert next(task for task in dashboard(client)["tasks"] if task["id"] == 7)["due_at"] == updated["draft"]["due_at"]


def test_replayed_request_does_not_duplicate_task_or_activity(client):
    turn(client, COMMAND)
    request = uuid4().hex
    result = turn(client, "yes", request_id=request)
    assert turn(client, "yes", request_id=request) == result
    saved = dashboard(client)
    assert sum(task["title"] == "Stage decoration" for task in saved["tasks"]) == 1
    assert sum(item["title"] == "Stage decoration" for item in saved["activity"]) == 1


def test_persistence_after_app_restarts(tmp_path):
    path = tmp_path / "persistent.sqlite3"
    with authorized_client(path, lambda: NOW) as first:
        assert turn(first, COMMAND)["kind"] == "confirm"
    with authorized_client(path, lambda: NOW) as second:
        assert turn(second, "yes")["kind"] == "created"
    with authorized_client(path, lambda: NOW) as third:
        assert len(dashboard(third)["tasks"]) == 7


def test_ambiguous_completion_requires_exact_target(client):
    for title in ["Sound check in green room", "Sound check in speaker room"]:
        turn(client, f"Assign {title} to technical by 3 PM")
        turn(client, "yes")
    result = turn(client, "Mark sound check as complete")
    assert result["kind"] == "clarify"
    assert "More than one task matches" in result["message"]
    assert turn(client, "task number eight")["kind"] == "confirm"
    assert turn(client, "yes")["kind"] == "completed"


def test_ambiguous_assignment_clarifies_team(client):
    result = turn(client, "Assign print guest passes to hospitality and production by 5 PM")
    assert result["kind"] == "clarify"
    assert "multiple teams" in result["message"]
    assert turn(client, "hospitality team")["kind"] == "confirm"


def test_blank_and_invalid_session_are_rejected(client):
    response = client.post("/api/conversation", json={
        "session_id": SESSION, "request_id": uuid4().hex, "text": " ",
    })
    assert response.status_code == 422
    assert len(dashboard(client)["tasks"]) == 6



def test_hindi_completion(client):
    create = "मंच की सजावट शाम ५ बजे तक पूरा करना है, प्रोडक्शन टीम को सौंप दो।"
    assert turn(client, create, language="hi")["kind"] == "confirm"
    assert turn(client, "हाँ", language="hi")["kind"] == "created"
    result = turn(client, "मंच की सजावट पूरी हो गई।", language="hi")
    assert result["kind"] == "confirm"
    assert result["draft"]["title"] == "मंच की सजावट"
    assert turn(client, "हाँ", language="hi")["kind"] == "completed"


@pytest.mark.parametrize("voice_reply,period,hour", [
    ("AM", "AM", 5), ("subah", "AM", 5), ("ए एम", "AM", 5),
    ("5pm", "PM", 17), ("shaam", "PM", 17), ("पी एम", "PM", 17),
])
def test_ambiguous_deadline_resolves_before_confirmation(client, voice_reply, period, hour):
    before = dashboard(client)
    question = turn(client, AMBIGUOUS_COMMAND)
    assert question["kind"] == "clarify"
    assert "5:00 AM" in question["message"] and "5:00 PM" in question["message"]
    assert "due_at" not in question["draft"]
    assert turn(client, "haan")["kind"] == "clarify"
    assert turn(client, "haan nahin")["kind"] == "unknown"
    assert dashboard(client) == before

    readback = turn(client, voice_reply)
    assert readback["kind"] == "confirm"
    assert f"5:00 {period}" in readback["message"]
    assert readback["draft"]["due_at"] == f"2026-06-01T{hour:02}:00:00+05:30"
    assert dashboard(client) == before
    after = turn(client, "yes")["dashboard"]
    assert len(after["tasks"]) == len(before["tasks"]) + 1


@pytest.mark.parametrize("clock,expected", [
    ("shaam ke 5 baje", "2026-06-01T17:00:00+05:30"),
    ("subah 9 baje", "2026-06-01T09:00:00+05:30"),
    ("kal dopahar 2 baje", "2026-06-02T14:00:00+05:30"),
    ("aaj raat 8 baje", "2026-06-01T20:00:00+05:30"),
    ("aaj raat 12 baje", "2026-06-02T00:00:00+05:30"),
    ("आज रात आठ बजे", "2026-06-01T20:00:00+05:30"),
    ("कल दोपहर के दो बजे", "2026-06-02T14:00:00+05:30"),
    ("सुबह के ९ बजे", "2026-06-01T09:00:00+05:30"),
    ("5 बजे पी एम", "2026-06-01T17:00:00+05:30"),
    ("5 baje in the evening", "2026-06-01T17:00:00+05:30"),
    ("04:30 PM", "2026-06-01T16:30:00+05:30"),
    ("05:30", "2026-06-01T05:30:00+05:30"),
    ("17:30", "2026-06-01T17:30:00+05:30"),
])
def test_indian_time_expressions(client, clock, expected):
    result = turn(client, f"Stage decoration {clock}, production team ko assign karo")
    assert result["kind"] == "confirm", result
    assert result["draft"]["due_at"] == expected
    assert result["draft"]["title"] == "Stage decoration"


def test_clarification_keeps_tomorrow_and_uses_kolkata_date(tmp_path):
    instant = datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc)
    with authorized_client(tmp_path / "timezone.sqlite3", lambda: instant) as client:
        data = dashboard(client)
        assert data["event"]["date"] == "2026-06-02"
        assert data["event"]["time_zone"] == "Asia/Kolkata"
        assert data["itinerary"][0]["starts_at"] == "2026-06-02T09:00:00+05:30"
        question = turn(client, AMBIGUOUS_COMMAND.replace("5 baje", "kal 5 baje"))
        assert question["kind"] == "clarify"
        assert "tomorrow" in question["message"]
        result = turn(client, "5 AM")
        assert result["draft"]["due_at"] == "2026-06-03T05:00:00+05:30"
        task = next(task for task in turn(client, "haan")["dashboard"]["tasks"] if task["id"] == 7)
        assert task["created_at"] == "2026-06-02T01:30:00+05:30"


def test_duplicate_voice_confirmations_with_different_request_ids(client):
    assert turn(client, COMMAND)["kind"] == "confirm"
    simultaneous = Barrier(2)

    def confirm(utterance):
        simultaneous.wait(timeout=5)
        return turn(client, utterance)["kind"]

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(confirm, ("yes yes", "हाँ हाँ")))
    assert sorted(outcomes) == ["created", "info"]
    assert turn(client, "haan")["kind"] == "info"
    result = dashboard(client)
    assert sum(task["title"] == "Stage decoration" for task in result["tasks"]) == 1
    assert sum(item["title"] == "Stage decoration" for item in result["activity"]) == 1


def test_voice_completion_can_switch_scripts_and_updates_dashboard_in_response(client):
    turn(client, COMMAND)
    created = turn(client, "येस")
    assert created["kind"] == "created"
    assert len(created["dashboard"]["tasks"]) == 7
    prompt = turn(client, "स्टेज डेकोरेशन हो गया")
    assert prompt["kind"] == "confirm"
    assert prompt["draft"]["title"] == "Stage decoration"
    completed = turn(client, "haan ji")
    assert completed["kind"] == "completed"
    snapshot = completed["dashboard"]
    assert sum(task["status"] == "completed" for task in snapshot["tasks"]) == 4
    assert snapshot["activity"][0]["action"] == "completed"
    assert turn(client, "yes")["kind"] == "info"


@pytest.mark.parametrize("query,language,localized", [
    ("Show today's pending tasks.", "en", "pending tasks today"),
    ("Aaj ke pending tasks batao.", "hinglish", "Aaj ke pending tasks"),
    ("आज के पेंडिंग टास्क बताओ।", "hi", "आज के बाकी काम"),
    ("आज के बाकी काम बताओ।", "hi", "आज के बाकी काम"),
])
def test_pending_intent_identical_db_results_in_each_language(client, query, language, localized):
    before = dashboard(client)
    assert turn(client, "Assign tomorrow signs to production by 5 PM tomorrow")["kind"] == "confirm"
    assert turn(client, "yes")["kind"] == "created"
    result = turn(client, query, language=language)
    expected = [task["id"] for task in before["tasks"] if task["status"] == "open"]
    assert result["kind"] == "result" and result["draft"] is None
    assert [task["id"] for task in result["items"]] == expected
    assert localized in result["message"] and localized in result["spoken"]
    assert all(task["title"] in result["message"] for task in result["items"])
    assert "tomorrow signs" not in result["message"]
    assert turn(client, "yes")["kind"] == "info"


def test_read_completed_progress_and_itinerary_without_consuming_draft(client):
    prompt = turn(client, COMMAND)
    done = turn(client, "Aaj ke complete hue kaam batao", language="hinglish")
    assert done["kind"] == "result"
    assert len(done["items"]) == 3 and all(task["status"] == "completed" for task in done["items"])
    assert done["draft"] == prompt["draft"]
    progress = turn(client, "इवेंट की प्रगति बताओ", language="hi")
    assert progress["progress"] == {"total": 6, "completed": 3, "pending": 3, "percent": 50}
    assert "50 प्रतिशत" in progress["message"]
    itinerary = turn(client, "Aaj ka schedule batao", language="hinglish")
    assert itinerary["items"] == dashboard(client)["itinerary"]
    assert len(itinerary["message"].splitlines()) == 6
    assert itinerary["items"][-1]["title"] not in itinerary["spoken"]
    assert turn(client, "haan")["kind"] == "created"


@pytest.mark.parametrize("sentence", [
    "I went outside at 5 PM",
    "Print green room signs",
    "hello how are you",
    "मुझे आज घर जाना है",
    "aaj raat khana khaana hai",
    "mujhe woh bottle saunp do",
    "this is progress",
    "he said stage decoration production team ko assign karo",
    "please don't assign the banner to production by 5 PM",
])
def test_unrelated_speech_never_starts_a_task(client, sentence):
    before = dashboard(client)
    result = turn(client, sentence)
    assert result["kind"] == "unknown" and result["draft"] is None
    assert "pending or completed tasks" in result["message"]
    assert turn(client, "yes")["kind"] == "info"
    assert dashboard(client) == before


def test_missing_information_accepts_only_contextual_answers(client):
    incomplete = turn(client, "Assign to production by 6 PM")
    assert incomplete["draft"]["phase"] == "collecting"
    assert "task name is" in incomplete["message"]
    unrelated = turn(client, "We should go out at 5 PM")
    assert unrelated["kind"] == "unknown" and unrelated["draft"] == incomplete["draft"]
    assert turn(client, "क्या हाल है", language="hi")["kind"] == "unknown"
    assert turn(client, "yes")["kind"] == "clarify"
    named = turn(client, "Kaam ka naam hai Put up sponsor signs")
    assert named["kind"] == "confirm" and named["draft"]["title"] == "Put up sponsor signs"
    assert len(dashboard(client)["tasks"]) == 6
    assert turn(client, "haan")["kind"] == "created"


@pytest.mark.parametrize("utterance", ["Cancel", "Nahi", "Rehne do", "रद्द करो", "रहने दो"])
def test_cancel_and_clear_incomplete_or_confirmable_drafts(client, utterance):
    assert turn(client, COMMAND)["kind"] == "confirm"
    assert turn(client, utterance)["draft"] is None
    assert turn(client, "haan")["kind"] == "info"
    assert turn(client, "Create a task")["kind"] == "clarify"
    cancelled = turn(client, utterance)
    assert cancelled["kind"] == "cancelled" and cancelled["draft"] is None
    assert turn(client, "Production team")["kind"] == "unknown"
    assert len(dashboard(client)["tasks"]) == 6


def test_voice_correction_requires_fresh_confirmation(client):
    assert turn(client, "Change the deadline to 6 PM")["kind"] == "info"
    assert turn(client, COMMAND)["kind"] == "confirm"
    corrected = turn(client, "Change the deadline to 6 baje")
    assert corrected["kind"] == "clarify" and "AM" in corrected["message"]
    assert turn(client, "shaam")["draft"]["due_at"].endswith("18:00:00+05:30")
    reassigned = turn(client, "Change team to technical")
    assert reassigned["kind"] == "confirm" and reassigned["draft"]["team"] == "technical"
    renamed = turn(client, "Rename to Decorate the entrance")
    assert renamed["kind"] == "confirm"
    assert len(dashboard(client)["tasks"]) == 6
    saved = turn(client, "yes")
    assert saved["kind"] == "created" and saved["draft"] is None
    task = next(task for task in saved["dashboard"]["tasks"] if task["id"] == 7)
    assert task["title"] == "Decorate the entrance"
    assert task["team"] == "technical" and task["due_at"].endswith("18:00:00+05:30")


def test_task_edit_and_delete_require_confirmation(client):
    before = dashboard(client)
    assert turn(client, "Edit task #1")["kind"] == "clarify"
    assert turn(client, "team is production")["kind"] == "confirm"
    assert dashboard(client) == before
    assert turn(client, "Rehne do")["kind"] == "cancelled"
    assert turn(client, "yes")["kind"] == "info"
    assert turn(client, "टास्क नंबर एक एडिट करो", language="hi")["kind"] == "clarify"
    assert turn(client, "टीम है प्रोडक्शन", language="hi")["kind"] == "confirm"
    edited = turn(client, "हाँ", language="hi")
    assert edited["kind"] == "edited" and edited["draft"] is None
    assert next(task for task in edited["dashboard"]["tasks"] if task["id"] == 1)["team"] == "production"
    assert turn(client, "Delete task #1")["kind"] == "confirm"
    assert any(task["id"] == 1 for task in dashboard(client)["tasks"])
    removed = turn(client, "yes")
    assert removed["kind"] == "deleted" and removed["draft"] is None
    assert all(task["id"] != 1 for task in removed["dashboard"]["tasks"])
    assert turn(client, "yes")["kind"] == "info"
    assert all(task["id"] != 1 for task in turn(client, "List pending tasks")["items"])


def test_same_task_cannot_be_created_twice_across_sessions(client):
    other = "a-different-session"
    assert turn(client, COMMAND)["kind"] == "confirm"
    assert turn(client, COMMAND.replace("Stage decoration", "स्टेज डेकोरेशन"), session=other)["kind"] == "confirm"
    assert turn(client, "haan")["kind"] == "created"
    duplicate = turn(client, "yes", session=other)
    assert duplicate["kind"] == "info" and duplicate["draft"] is None
    assert "already exists" in duplicate["message"]
    assert len(dashboard(client)["tasks"]) == 7


def test_delete_rechecks_task_if_another_session_changes_it(client):
    other = "a-different-session"
    assert turn(client, "Delete task #1")["kind"] == "confirm"
    assert turn(client, "Edit task #1", session=other)["kind"] == "clarify"
    assert turn(client, "rename to Main stage audio test", session=other)["kind"] == "confirm"
    assert turn(client, "yes", session=other)["kind"] == "edited"
    stale = turn(client, "yes")
    assert stale["kind"] == "info" and stale["draft"] is None
    assert any(task["title"] == "Main stage audio test" for task in dashboard(client)["tasks"])


def test_itinerary_only_returns_actual_items_for_today(tmp_path):
    path = tmp_path / "different-day.sqlite3"
    with authorized_client(path, lambda: NOW):
        pass
    with authorized_client(path, lambda: NOW.replace(day=2)) as client:
        result = turn(client, "आज का कार्यक्रम बताओ", language="hi")
        assert result["kind"] == "result" and result["items"] == []
        assert "कोई कार्यक्रम" in result["message"]


def test_hinglish_unknown_reply_is_localized(client):
    result = turn(client, "Mujhe ghar jaana hai", language="hinglish")
    assert result["kind"] == "unknown" and "samajh nahi aayi" in result["message"]


def test_confirmation_for_an_earlier_revision_cannot_apply_a_correction(client):
    original = turn(client, COMMAND)["draft"]
    revised = turn(client, "Actually, make it 6 PM")["draft"]
    assert original["confirmation_id"] != revised["confirmation_id"]
    stale = turn(client, "yes", confirmation_id=original["confirmation_id"])
    assert stale["kind"] == "confirm" and len(dashboard(client)["tasks"]) == 6
    assert turn(client, "yes", confirmation_id=revised["confirmation_id"])["kind"] == "created"


def test_existing_sqlite_schema_upgrades_without_losing_tasks(tmp_path):
    import sqlite3

    from backend.event import seed
    from backend.migrate import create_migrated_copy
    from backend.migrations import ROUND2_SCHEMA

    path = tmp_path / "original.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript(ROUND2_SCHEMA.replace("completed_at TEXT,\n    deleted_at TEXT", "completed_at TEXT"))
        seed(db, NOW)
        db.execute("UPDATE tasks SET title = 'Existing sound run' WHERE id = 1")
    migrated = create_migrated_copy(path, tmp_path / "migrated.sqlite3", now=NOW)
    with authorized_client(migrated, lambda: NOW) as client:
        assert any(task["title"] == "Existing sound run" for task in dashboard(client)["tasks"])
        assert turn(client, "Delete task #1")["kind"] == "confirm"
        assert turn(client, "yes")["kind"] == "deleted"


@pytest.mark.parametrize("deadline_phrase", [
    "7 PM today",
    "7:00 p.m. today",
    "seven P M today",
    "7, PM today",
    "seven this evening",
    "seven o’clock this evening",
])
def test_english_assignment_confirmation_and_completion(client, deadline_phrase):
    title = "flower arrangement"
    result = turn(client, f"Assign {title} to the production team by {deadline_phrase}.", language="en")
    assert result["kind"] == "confirm"
    assert result["draft"]["title"] == title
    assert result["draft"]["team"] == "production"
    assert result["draft"]["due_at"] == "2026-06-01T19:00:00+05:30"
    assert "today at 7:00 PM IST" in result["message"]
    assert all(task["title"] != title for task in dashboard(client)["tasks"])

    confirmed = turn(client, "Yes, please.", language="en", confirmation_id=result["draft"]["confirmation_id"])
    assert confirmed["kind"] == "created"
    assert turn(client, "Yes.", language="en")["kind"] == "info"
    assert len([task for task in confirmed["dashboard"]["tasks"] if task["title"] == title]) == 1

    completion = turn(client, "Mark flower arrangement as completed.", language="en")
    assert completion["kind"] == "confirm"
    task_id = completion["draft"]["task_id"]
    assert next(task for task in dashboard(client)["tasks"] if task["id"] == task_id)["status"] == "open"
    saved = turn(client, "Yes.", language="en", confirmation_id=completion["draft"]["confirmation_id"])
    assert saved["kind"] == "completed"
    assert next(task for task in saved["dashboard"]["tasks"] if task["id"] == task_id)["status"] == "completed"


@pytest.mark.parametrize("reply", ["seven this evening", "this evening"])
def test_english_this_evening_overrides_ambiguous_tomorrow_draft(client, reply):
    prompt = turn(client, "Assign flower arrangement to production by seven tomorrow.", language="en")
    assert prompt["kind"] == "clarify"
    assert "tomorrow" in prompt["message"]
    resolved = turn(client, reply, language="en")
    assert resolved["kind"] == "confirm"
    assert resolved["draft"]["due_at"] == "2026-06-01T19:00:00+05:30"


def test_voice_diagnostics_echo_english_intent_and_use_a_new_session(client):
    original = turn(client, COMMAND, language="hinglish")
    assert original["kind"] == "confirm"
    assert "diagnostics" not in original
    english_session = uuid4().hex
    command = "Assign flower arrangement to the production team by 7 PM today."
    result = client.post("/api/conversation", json={
        "session_id": english_session, "request_id": uuid4().hex,
        "text": command, "language": "en", "diagnostics": True,
    })
    assert result.status_code == 200
    data = result.json()
    assert data["kind"] == "confirm"
    assert data["intent"] == "create"
    assert data["diagnostics"] == {"received_text": command, "language": "en"}
    assert data["draft"]["title"] == "flower arrangement"
    assert turn(client, "yes", session=uuid4().hex, language="en")["kind"] == "info"
    assert len(dashboard(client)["tasks"]) == 6
