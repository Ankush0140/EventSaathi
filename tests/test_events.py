from contextlib import closing
from datetime import timedelta
import sqlite3

import pytest

from backend.migrate import create_migrated_copy
from backend.migrations import MIGRATIONS
from test_auth import NOW, browser, confirm, create_task, enroll, environment, invite, login, voice


EVENT = {
    "name": "Goa Wedding", "category": "wedding", "venue": "Grand Hall", "city": "Goa",
    "start_date": "2026-12-07", "end_date": "2026-12-08", "status": "active", "description": "Two-day event",
}
ITEM = {"title": "Reception photos", "date": "2026-12-08", "starts": "18:30", "ends": "19:15",
        "location": "Lobby", "team_id": "photography", "notes": "Bring batteries"}


def event(client, **changes):
    response = client.post("/api/events", json={**EVENT, **changes})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def templates(client, event_id):
    response = client.post(f"/api/events/{event_id}/team-templates")
    assert response.status_code == 200, response.text
    return response.json()["created"]


def targeted_code(client, event_id, target="crew-person"):
    response = client.post(f"/api/events/{event_id}/enrollment-codes",
                           json={"team_id": "photography", "target_username": target})
    assert response.status_code == 201, response.text
    return response.json()["code"]


def test_event_metadata_creation_edit_roles_and_counts(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as guest:
        assert guest.get("/api/events").status_code == 401
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert member.post("/api/events", json=EVENT).status_code == 403
        assert manager.post("/api/events", json={**EVENT, "end_date": "2026-12-06"}).status_code == 422
        event_id = event(manager)
        assert member.get(f"/api/events/{event_id}/dashboard").status_code == 404
        assert event_id not in {row["id"] for row in member.get("/api/events").json()}
        assert templates(manager, event_id)
        task = create_task(manager, "Garland arrangement", event=event_id)
        assert confirm(manager, voice(manager, f"Complete task #{task['id']}", event=event_id),
                       event=event_id).is_success
        create_task(manager, "Check microphones", event=event_id)
        assert manager.put(f"/api/events/{event_id}/details",
                           json={**EVENT, "venue": "Garden", "category": "social", "status": "completed"}).is_success
        row = next(item for item in manager.get("/api/events").json() if item["id"] == event_id)
        assert (row["venue"], row["category"], row["status"], row["role"]) == ("Garden", "social", "completed", "manager")
        assert (row["task_count"], row["completed_count"], row["pending_count"], row["assigned_team_count"]) == (2, 1, 1, 1)


def test_archive_preserves_history_and_invalidates_proposal(environment):
    app, store, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        event_id = event(manager)
        templates(manager, event_id)
        task = create_task(manager, "Garland arrangement", event=event_id)
        pending = voice(manager, f"Complete task #{task['id']}", event=event_id)
        assert manager.post(f"/api/events/{event_id}/itinerary", json=ITEM).is_success
        assert manager.post(f"/api/events/{event_id}/archive").json()["status"] == "archived"
        assert manager.get(f"/api/events/{event_id}/dashboard").json()["tasks"][0]["id"] == task["id"]
        assert manager.post(f"/api/events/{event_id}/itinerary", json=ITEM).status_code == 409
        assert manager.post(f"/api/events/{event_id}/team-templates").status_code == 409
        assert targeted_rejected(manager, event_id)
        assert voice(manager, f"Complete task #{task['id']}", event=event_id).status_code == 409
        assert confirm(manager, pending, event=event_id).json()["kind"] == "info"
        assert manager.put(f"/api/events/{event_id}/details", json=EVENT).is_success
        assert confirm(manager, pending, event=event_id).json()["kind"] == "info"
        with store.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM activity WHERE event_id=?", (event_id,)).fetchone()[0] == 1


def targeted_rejected(client, event_id):
    return client.post(f"/api/events/{event_id}/enrollment-codes",
                       json={"team_id": "photography", "target_username": "crew-person"}).status_code == 409


@pytest.mark.parametrize("language, phrase", [
    ("en", "Assign lighting test to glow crew by 7 PM today"),
    ("hinglish", "Lighting test aaj shaam 7 baje tak roshni team ko assign karo"),
    ("hi", "लाइटिंग टेस्ट आज शाम 7 बजे तक रोशनी टीम को असाइन करो"),
])
def test_custom_team_aliases_are_local_and_match_voice(environment, language, phrase):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        event_id = event(manager)
        assert manager.put(f"/api/events/{event_id}/teams/lighting", json={
            "name": "Lighting", "hindi_name": "प्रकाश", "aliases": ["glow crew", "roshni team", "रोशनी टीम"],
        }).is_success
        assert "production" in templates(manager, event_id)
        assert templates(manager, event_id) == []
        assert voice(manager, phrase, event=event_id, language=language).json()["draft"]["team"] == "lighting"
        response = voice(manager, phrase, event=1, language=language)
        assert not response.json().get("draft") or response.json()["draft"].get("team") != "lighting"
        assert manager.put("/api/events/1/tasks/1/assignment",
                           json={"team_id": "lighting", "version": 1}).status_code == 404


def test_targeted_invitation_expiry_reuse_and_membership_isolation(environment):
    app, _, tick, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as other, browser(app) as guest:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert enroll(other, invite(manager), "other-crew").is_success
        event_id = event(manager)
        templates(manager, event_id)
        assert member.post(f"/api/events/{event_id}/select").status_code == 404
        code = targeted_code(manager, event_id, "CREW-PERSON")
        path = "/api/auth/redeem-invitation"
        assert guest.post(path, json={"code": code}).status_code == 401
        assert enroll(guest, code, "new-account").status_code == 400
        assert other.post(path, json={"code": code}).status_code == 400
        response = member.post(path, json={"code": code})
        assert response.is_success, response.text
        membership = next(item for item in response.json()["events"] if item["id"] == event_id)
        assert (membership["role"], membership["team_id"]) == ("member", "photography")
        assert member.post(path, json={"code": code}).status_code == 400
        assert member.post(f"/api/events/{event_id}/enrollment-codes", json={"team_id": "photography"}).status_code == 403
        assert member.put(f"/api/events/{event_id}/members/{response.json()['user']['id']}",
                          json={"role": "manager"}).status_code == 403
        expiring = targeted_code(manager, event_id, "other-crew")
        tick[0] += timedelta(minutes=31)
        assert other.post(path, json={"code": expiring}).status_code == 400


def test_multiday_itinerary_scoped_by_team_and_ist_date(environment):
    app, _, tick, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        event_id = event(manager)
        templates(manager, event_id)
        assert enroll(member, invite(manager, "photography", event=event_id)).is_success
        path = f"/api/events/{event_id}/itinerary"
        assert manager.post(path, json={**ITEM, "date": "2026-12-09"}).status_code == 422
        assert manager.post(path, json={**ITEM, "ends": "17:00"}).status_code == 422
        assert manager.post(path, json={**ITEM, "team_id": "technical"}).status_code == 404
        row_id = manager.post(path, json=ITEM).json()["id"]
        assert manager.put(path + f"/{row_id}", json={**ITEM, "title": "Portraits"}).is_success
        assert manager.post(path, json={**ITEM, "title": "Security briefing", "team_id": "security"}).is_success
        assert member.post(path, json=ITEM).status_code == 403
        assert len(manager.get(path).json()) == 2
        filtered = member.get(path).json()
        assert [row["title"] for row in filtered] == ["Portraits"]
        assert filtered[0]["ends_at"] == "2026-12-08T19:15:00+05:30"
        assert member.get(f"/api/events/{event_id}/dashboard").json()["itinerary"] == filtered
        assert voice(member, "Aaj ka schedule batao", event=event_id, language="hinglish").json()["items"] == []
        tick[0] += timedelta(days=1)
        assert login(member, "crew-person").is_success
        assert login(manager).is_success
        assert voice(member, "आज का कार्यक्रम बताओ", event=event_id, language="hi").json()["items"] == filtered
        assert manager.put(f"/api/events/{event_id}/details", json={**EVENT, "end_date": "2026-12-07"}).status_code == 409
        assert manager.delete(path + f"/{row_id}").is_success
        assert member.get(path).json() == []


def test_voice_switch_named_queries_private_ambiguity_and_stale_confirmations(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        goa = event(manager)
        corporate = event(manager, name="Corporate R&R")
        event(manager, name="Corporate Expo")
        templates(manager, goa)
        create_task(manager, "Check garlands", event=goa)
        assert enroll(member, invite(manager)).is_success
        unlisted = voice(member, "Switch to Corporate R&R").json()
        assert unlisted["kind"] == "unknown" and "Corporate" not in unlisted["message"]
        private_query = voice(member, "Goa wedding ke pending tasks batao", language="hinglish").json()
        assert private_query["kind"] == "unknown" and "Goa" not in private_query["message"]
        assert manager.post("/api/events/1/select").is_success
        proposal = voice(manager, "Assign Entry signage to production by 7 PM today")
        assert proposal.json()["kind"] == "confirm"
        ambiguous = voice(manager, "Switch to Corporate").json()
        assert ambiguous["kind"] == "clarify_event" and "Corporate Expo" in ambiguous["message"]
        for text, language in [("Goa wedding ke pending tasks batao", "hinglish"),
                               ("Show pending tasks for Goa wedding", "en")]:
            result = voice(manager, text, language=language).json()
            assert result["kind"] == "result"
            assert [row["title"] for row in result["items"]] == ["Check garlands"]
            assert "switch_event_id" not in result
        assert voice(manager, "Switch to Corporate R and R").json()["switch_event_id"] == corporate
        assert confirm(manager, proposal).status_code == 409
        assert manager.post("/api/events/1/select").is_success
        assert confirm(manager, proposal).json()["kind"] == "info"


def test_v2_copy_upgrade_preserves_event_and_legacy_itinerary(tmp_path):
    source, destination = tmp_path / "source.sqlite3", tmp_path / "destination.sqlite3"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        for version, migration in enumerate(MIGRATIONS[:2], 1):
            migration(db, NOW, False)
            db.execute(f"PRAGMA user_version={version}")
        before = db.execute("SELECT event_id,position,starts_at FROM itinerary_items").fetchall()
    original = source.read_bytes()
    create_migrated_copy(source, destination, now=NOW)
    assert source.read_bytes() == original
    with closing(sqlite3.connect(destination)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT event_id,position,starts_at FROM itinerary_items").fetchall() == before
        assert db.execute("SELECT status,event_date=end_date FROM events").fetchone() == ("active", 1)
