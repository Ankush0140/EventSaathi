from uuid import uuid4

import pytest

from test_auth import NOW, browser, create_task, enroll, environment, invite, login, voice
from test_coordination import ROOT, current, snapshot


def test_manual_manager_edit_is_atomic_and_delete_requires_current_version(environment):
    app, store, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as guest:
        assert login(manager).is_success
        assert enroll(member, invite(manager, "technical")).is_success
        member_id = member.get("/api/auth/session").json()["user"]["id"]
        task = create_task(manager, "Original staging")
        path = f"{ROOT}/tasks/{task['id']}"
        changes = {"title": "Check stage wiring", "team_id": "technical", "assignee_user_id": member_id,
                   "priority": "high", "status": "in_progress", "due_at": "2026-12-12T11:30:00Z",
                   "version": task["version"]}
        assert guest.patch(path, json=changes).status_code == 401
        assert member.patch(path, json=changes).status_code == 403
        assert manager.patch(path, json={**changes, "team_id": "production"}).status_code == 422
        assert current(snapshot(manager).json(), task["id"]) == task
        updated = manager.patch(path, json=changes)
        assert updated.status_code == 200 and updated.json()["version"] == task["version"] + 1
        updated = current(snapshot(member).json(), task["id"])
        assert [updated[key] for key in ("title", "team", "assignee_user_id", "priority", "status", "due_at")] == [
            "Check stage wiring", "technical", member_id, "high", "in_progress", "2026-12-12T17:00:00+05:30",
        ]
        assert manager.patch(path, json=changes).status_code == 409
        assert member.delete(path, params={"version": updated["version"]}).status_code == 403
        assert manager.delete(path, params={"version": task["version"]}).status_code == 409
        assert manager.delete(path, params={"version": updated["version"]}, headers={"x-csrf-token": ""}).status_code == 403
        assert manager.delete(path, params={"version": updated["version"]}).is_success
        assert task["id"] not in [row["id"] for row in snapshot(manager).json()["tasks"]]
        with store.connect() as db:
            assert db.execute("SELECT deleted_at FROM tasks WHERE id=?", (task["id"],)).fetchone()[0] == NOW.isoformat()


def test_member_manual_start_and_completion_syncs_manager_and_notifies_once(environment):
    app, _, tick, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as peer:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert enroll(peer, invite(manager), "peer-member").is_success
        member_id = member.get("/api/auth/session").json()["user"]["id"]
        task = create_task(manager, "Manual execution check")
        path = f"{ROOT}/tasks/{task['id']}"
        version = manager.put(path + "/assignment", json={"team_id": "production", "assignee_user_id": member_id,
                              "version": task["version"]}).json()["version"]
        assert peer.patch(path, json={"status": "completed", "version": version}).status_code == 403
        assert member.patch(path, json={"title": "Unauthorized", "version": version}).status_code == 403
        assert member.delete(path, params={"version": version}).status_code == 403
        started = member.patch(path, json={"status": "in_progress", "version": version})
        assert started.is_success and started.json()["version"] == version + 1
        original = snapshot(manager)
        assert current(original.json(), task["id"])["status"] == "in_progress"
        tick[0] = NOW.replace(minute=8)
        completed = {"status": "completed", "version": version + 1}
        assert member.patch(path, json=completed).is_success
        assert member.patch(path, json=completed).status_code == 409
        changed = snapshot(manager, tag=original.headers["etag"])
        assert changed.status_code == 200
        data = changed.json()
        assert current(data, task["id"])["completed_at"] == tick[0].isoformat()
        assert sum(row["status"] == "completed" for row in data["tasks"]) == 1 + sum(
            row["status"] == "completed" for row in original.json()["tasks"]
        )
        assert data["activity"][0]["action"] == "completed"
        assert data["activity"][0]["actor"] == "Crew-Person"
        assert [row["message"] for row in data["notifications"]] == ['Task “Manual execution check” was completed.']
        assert snapshot(manager, tag=changed.headers["etag"]).status_code == 304


@pytest.mark.parametrize("phrase", ["Haan", "Haan kar do", "हां", "हाँ", "हां कर दो", "हाँ कर दो", "Yes", "Yes, confirm", "Confirm"])
def test_member_voice_completion_phrases_require_exact_token_and_clear_proposal(environment, phrase):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        task = create_task(manager, "Voice execution check")
        proposal_id = uuid4().hex
        command = f"Complete task #{task['id']}"
        proposal = voice(member, command, request_id=proposal_id).json()
        token = proposal["draft"]["confirmation_id"]
        wrong = voice(member, phrase, confirmation="f" * 32).json()
        assert wrong["kind"] == "confirm"
        assert current(snapshot(manager).json(), task["id"])["status"] == "open"
        request_id = uuid4().hex
        result = voice(member, phrase, confirmation=token, request_id=request_id).json()
        assert result["kind"] == "completed" and result["draft"] is None
        assert voice(member, phrase, confirmation=token, request_id=request_id).json() == result
        assert voice(member, phrase, confirmation=token).json()["draft"] is None
        delayed = voice(member, command, request_id=proposal_id).json()
        assert delayed["kind"] == "info" and delayed["draft"] is None
        data = snapshot(manager).json()
        assert sum(row["action"] == "completed" and row["title"] == task["title"] for row in data["activity"]) == 1
        assert len(data["notifications"]) == 1


@pytest.mark.parametrize("phrase", ["Cancel", "Nahi", "Rehne do", "रद्द करो", "मत करो"])
def test_voice_cancel_invalidates_confirmation(environment, phrase):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        draft = voice(manager, "Assign Test cables to production by 7 PM today").json()["draft"]
        assert voice(manager, phrase).json()["kind"] == "cancelled"
        assert voice(manager, "Yes", confirmation=draft["confirmation_id"]).json()["draft"] is None


@pytest.mark.parametrize("command,language,title,expected", [
    ("Assign Flower arrangement to production by 12 December at 5 PM", "en", "Flower arrangement", "2026-12-12"),
    ("Assign Flower arrangement to production by December 12th at 5 PM", "en", "Flower arrangement", "2026-12-12"),
    ("Stage setup 12 December shaam 5 baje tak production team ko assign karo", "hinglish", "Stage setup", "2026-12-12"),
    ("Stage setup barah disambar shaam 5 baje tak production team ko assign karo", "hinglish", "Stage setup", "2026-12-12"),
    ("मंच की सजावट १२ दिसंबर को शाम ५ बजे तक प्रोडक्शन टीम को सौंप दो", "hi", "मंच की सजावट", "2026-12-12"),
    ("Assign Stage setup to production by 2027-01-03 at 5 PM", "en", "Stage setup", "2027-01-03"),
    ("Assign Stage setup to production by 12/12/2026 at 5 PM", "en", "Stage setup", "2026-12-12"),
    ("Assign Stage setup to production by 5 PM tomorrow", "en", "Stage setup", "2026-12-08"),
    ("Stage setup kal shaam 5 baje tak production team ko assign karo", "hinglish", "Stage setup", "2026-12-08"),
])
def test_voice_calendar_deadlines_exclude_date_from_task_title(environment, command, language, title, expected):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        proposed = voice(manager, command, language=language).json()
        assert proposed["kind"] == "confirm", proposed
        draft = proposed["draft"]
        assert draft["title"] == title and draft["due_at"] == expected + "T17:00:00+05:30"


@pytest.mark.parametrize("date_phrase", ["31 November", "32/12", "12 Decembrr", "on the 12th of Blarg", "on December"])
def test_invalid_date_blocks_clock_only_replies_and_requires_a_valid_replacement(environment, date_phrase):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        proposed = voice(manager, f"Assign Stage setup to production {date_phrase} at 5 PM").json()
        assert proposed["kind"] == "clarify" and proposed["draft"]["date_error"], proposed
        assert voice(manager, "5 PM").json()["kind"] == "clarify"
        assert voice(manager, "Yes").json()["kind"] == "clarify"
        corrected = voice(manager, "12 December").json()
        assert corrected["kind"] == "clarify" and "12 Dec" in corrected["message"]
        final = voice(manager, "5 PM").json()
        assert final["draft"]["due_at"] == "2026-12-12T17:00:00+05:30"
        assert final["draft"]["title"] == "Stage setup"


def test_title_and_deadline_correction_rotates_proposal_token(environment):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        first = voice(manager, "Assign Flower arraignment to production by 12 December at 5 PM").json()["draft"]
        rename = voice(manager, "Task name is flower arrangement").json()["draft"]
        date = voice(manager, "Change the deadline to 13 December at 6 PM").json()["draft"]
        assert date["title"] == "flower arrangement"
        assert date["due_at"] == "2026-12-13T18:00:00+05:30"
        assert len({draft["confirmation_id"] for draft in (first, rename, date)}) == 3
        assert voice(manager, "Yes", confirmation=first["confirmation_id"]).json()["kind"] == "confirm"
        assert voice(manager, "Yes", confirmation=date["confirmation_id"]).json()["kind"] == "created"


def test_cached_proposal_cannot_reopen_after_another_session_completes_the_task(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        task = create_task(manager, "Review stage")
        command = f"Complete task #{task['id']}"
        request_id = uuid4().hex
        proposed = voice(member, command, request_id=request_id).json()["draft"]
        assert manager.patch(f"{ROOT}/tasks/{task['id']}",
                             json={"status": "completed", "version": task["version"]}).is_success
        replayed = voice(member, command, request_id=request_id).json()
        assert replayed["kind"] == "info" and replayed["draft"] is None
        assert voice(member, "Confirm", confirmation=proposed["confirmation_id"]).json()["draft"] is None


def test_explicit_overnight_clock_keeps_the_calendar_day(environment):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        proposal = voice(manager, "Stage check 12 December raat 2 baje tak production team ko assign karo",
                         language="hinglish").json()
        assert proposal["draft"]["due_at"] == "2026-12-12T02:00:00+05:30"


@pytest.mark.parametrize("phrase", [
    "प्रोडक्शन टीम को फूल की सजावट का काम दे दो",
    "प्रोडक्शन टीम को फूल की सजावट का काम देना है",
    "प्रोडक्शन टीम को फूल की सजावट का काम सौंप दो",
    "प्रोडक्शन टीम को फूल की सजावट का काम सौंपना है",
    "प्रोडक्शन टीम को फूल की सजावट की जिम्मेदारी दे दो",
    "प्रोडक्शन टीम को फूल की सजावट असाइन करो",
    "प्रोडक्शन टीम को फूल की सजावट का काम असाइन कर दो",
])
def test_natural_hindi_assignment_asks_for_deadline_and_requires_confirmation(environment, phrase):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        tasks_before = len(snapshot(manager).json()["tasks"])
        response = voice(manager, phrase, language="hi").json()
        assert response["intent"] == "create" and response["kind"] == "clarify", response
        assert response["draft"]["title"] == "फूल की सजावट"
        assert response["draft"]["team"] == "production"
        assert response["draft"].get("due_at") is None
        proposal = voice(manager, "कल शाम 5 बजे", language="hi").json()
        assert proposal["kind"] == "confirm", proposal
        assert snapshot(manager).json()["event"]["name"] in proposal["message"]
        assert len(snapshot(manager).json()["tasks"]) == tasks_before
        assert voice(manager, "हां कर दो", language="hi", confirmation=proposal["draft"]["confirmation_id"]).json()["kind"] == "created"


@pytest.mark.parametrize("language,phrase,expected_title", [
    ("en", "I'll find flower decoration to the production team by 5 PM tomorrow", "flower decoration"),
    ("hi", "प्रोडक्शन टीम को फूल की सजावट का काम कल शाम 5 बजे तक शॉप दो", "फूल की सजावट"),
    ("hinglish", "Flower decoration production team ko kal shaam 5 baje tak", "Flower decoration"),
])
def test_uncertain_assignment_suggestion_requires_resubmission_and_fresh_token(environment, language, phrase, expected_title):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        older = voice(manager, "Assign unrelated setup to production by 7 PM today").json()["draft"]
        before = snapshot(manager).json()
        result = voice(manager, phrase, language=language).json()
        assert result["intent"] == "unknown" and result["kind"] == "suggestion", result
        assert result["draft"] is None and len(result["suggestions"]) == 1
        assert voice(manager, "Yes", confirmation=older["confirmation_id"]).json()["kind"] == "info"
        assert snapshot(manager).json() == before
        proposed = voice(manager, result["suggestions"][0], language=language).json()
        assert proposed["kind"] == "confirm", proposed
        assert proposed["draft"]["title"] == expected_title
        assert proposed["draft"]["team"] == "production"
        assert proposed["draft"]["due_at"] == "2026-12-08T17:00:00+05:30"
        assert snapshot(manager).json() == before
        assert voice(manager, "Yes", confirmation=proposed["draft"]["confirmation_id"]).json()["kind"] == "created"


@pytest.mark.parametrize("phrase", ["I'll find", "शॉप दो"])
def test_reported_bare_misrecognition_prompts_review_without_guessing_fields(environment, phrase):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        response = voice(manager, phrase, language="hi").json()
        assert response["kind"] == "suggestion" and response["draft"] is None
        assert response["suggestions"] == ["काम बनाओ"]
        incomplete = voice(manager, response["suggestions"][0], language="hi").json()
        assert incomplete["kind"] == "clarify" and not incomplete["draft"].get("title")


def test_recovery_does_not_offer_an_assignment_on_a_negation_or_to_a_member(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert voice(manager, "Do not assign flowers to production team by 5 PM").json()["kind"] == "unknown"
        assert voice(member, "I'll find flowers to production team by 5 PM").json()["kind"] == "unknown"
        assert voice(member, "प्रोडक्शन टीम को फूल की सजावट का काम दे दो").status_code == 403


@pytest.mark.parametrize("phrase,intent", [
    ("शो पेंडिंग टास्क्स", "list_pending"),
    ("पेंडिंग टास्क्स बताओ", "list_pending"),
    ("शो कम्प्लीटेड टास्क्स", "list_completed"),
    ("इवेंट प्रोग्रेस बताओ", "event_progress"),
    ("आज का शेड्यूल बताओ", "today_itinerary"),
    ("शो completed टास्क्स", "list_completed"),
])
def test_devanagari_and_mixed_script_read_commands(environment, phrase, intent):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        reply = voice(manager, phrase, language="hi").json()
        assert reply["kind"] == "result" and reply["intent"] == intent
        assert reply["draft"] is None


def test_mixed_script_completion_disambiguates_and_requires_confirmation(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        first = create_task(manager, "Sound check front")
        second = create_task(manager, "Sound check rear")
        generic = voice(member, "टास्क कम्प्लीट करो", language="hi").json()
        assert generic["kind"] == "clarify"
        assert generic["draft"]["phase"] == "awaiting_task"
        assert voice(member, "हाँ", language="hi").json()["kind"] == "clarify"
        assert voice(member, "cancel").json()["kind"] == "cancelled"
        ambiguous = voice(member, "साउंड चेक कम्प्लीट मार्क करो", language="hi").json()
        assert ambiguous["kind"] == "clarify"
        assert {first["id"], second["id"]} <= {choice["id"] for choice in ambiguous["draft"]["choices"]}
        proposal = voice(member, f"टास्क नंबर {first['id']} कम्प्लीट करो", language="hi").json()
        assert proposal["kind"] == "confirm"
        assert current(snapshot(manager).json(), first["id"])["status"] == "open"
        assert voice(member, "हाँ", language="hi", confirmation="f" * 32).json()["kind"] == "confirm"
        result = voice(member, "हाँ", language="hi", confirmation=proposal["draft"]["confirmation_id"]).json()
        assert result["kind"] == "completed"
        assert current(snapshot(manager).json(), first["id"])["status"] == "completed"
        assert current(snapshot(manager).json(), second["id"])["status"] == "open"


@pytest.mark.parametrize("language,member_hint,manager_hint", [
    ("en", "you or your team", "assign, complete, edit, or delete"),
    ("hi", "अपनी टीम", "काम सौंपने"),
    ("hinglish", "apni team", "Task assign"),
])
def test_unknown_guidance_matches_the_authenticated_event_role(environment, language, member_hint, manager_hint):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert manager_hint in voice(manager, "weather banana", language=language).json()["message"]
        result = voice(member, "weather banana", language=language).json()
        assert member_hint in result["message"]
        assert manager_hint not in result["message"]
        assert voice(member, "Assign flowers to production by 5 PM", language=language).status_code == 403


@pytest.mark.parametrize("phrase,language,intent,pending", [
    ("Show Production tasks", "en", "list_tasks", False),
    ("शो प्रोडक्शन टास्क", "hi", "list_tasks", False),
    ("Production team ke tasks batao", "hinglish", "list_tasks", False),
    ("प्रोडक्शन टीम के पेंडिंग टास्क बताओ", "hi", "list_pending", True),
    ("Show completed tasks for Production", "en", "list_completed", False),
])
def test_team_queries_filter_visible_tasks_without_changing_data(environment, phrase, language, intent, pending):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        before = snapshot(manager).json()["tasks"]
        expected = {task["id"] for task in before if task["team"] == "production"
                    and (not pending or task["status"] != "completed")
                    and (intent != "list_completed" or task["status"] == "completed")}
        for client in (manager, member):
            result = voice(client, phrase, language=language).json()
            assert result["kind"] == "result" and result["intent"] == intent
            assert {task["id"] for task in result["items"]} == expected
            assert result["draft"] is None
        assert snapshot(manager).json()["tasks"] == before


@pytest.mark.parametrize("phrase,language", [
    ("Show Technical tasks", "en"),
    ("शो टेक्निकल टास्क", "hi"),
    ("Technical team ke tasks batao", "hinglish"),
    ("Show Payroll team tasks", "en"),
])
def test_member_team_query_never_falls_back_to_other_tasks(environment, phrase, language):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        create_task(manager, "Restricted lighting rehearsal", team="technical")
        assert snapshot(member).json()["tasks"]
        result = voice(member, phrase, language=language).json()
        assert result["kind"] == "result" and result["items"] == []
        assert "Restricted lighting rehearsal" not in result["message"]
        assert result["draft"] is None


def test_personal_tasks_exclude_tasks_assigned_to_other_members(environment):
    app, _, _, _ = environment
    with browser(app) as manager, browser(app) as member, browser(app) as teammate:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        assert enroll(teammate, invite(manager), "teammate").is_success
        your_id = member.get("/api/auth/session").json()["user"]["id"]
        other_id = teammate.get("/api/auth/session").json()["user"]["id"]
        yours = create_task(manager, "Assign test one")
        others = create_task(manager, "Assign test two")
        for task, assignee in ((yours, your_id), (others, other_id)):
            result = manager.put(f"{ROOT}/tasks/{task['id']}/assignment",
                                 json={"version": task["version"], "team_id": "production",
                                       "assignee_user_id": assignee})
            assert result.is_success
        result = voice(member, "Mere tasks batao", language="hinglish").json()
        assert result["intent"] == "list_tasks"
        rows = {task["id"] for task in result["items"]}
        assert yours["id"] in rows and others["id"] not in rows
        assert all(task["team"] == "production" for task in result["items"])


def test_empty_team_query_preserves_pending_proposal(environment):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        assert manager.put(f"{ROOT}/teams/rehearsal", json={"name": "Rehearsal"}).is_success
        proposed = voice(manager, "Assign Sweep set to production by 5 PM").json()["draft"]
        token = proposed["confirmation_id"]
        result = voice(manager, "Show Rehearsal tasks").json()
        assert result["kind"] == "result" and not result["items"]
        assert "Rehearsal" in result["message"] and "No matching tasks" in result["message"]
        assert result["draft"]["confirmation_id"] == token
        assert voice(manager, "Yes", confirmation=token).json()["kind"] == "created"
