from datetime import timedelta, timezone

import pytest

from backend.intent import Intent, classify
from test_auth import NOW, browser, confirm, enroll, environment, invite, login, voice
from test_coordination import snapshot, turn
from test_events import event, templates


COMMANDS = {
    Intent.READINESS: [
        "Is the event ready?", "Show event readiness", "Are we ready for the event?",
        "क्या इवेंट तैयार है?", "इवेंट की तैयारी बताओ",
        "Event ready hai kya?", "Event readiness batao", "Event ke liye hum ready hain kya?",
    ],
    Intent.CRITICAL_PENDING: [
        "Show pending critical tasks", "Which critical tasks are pending?",
        "बाकी ज़रूरी काम बताओ", "ज़रूरी पेंडिंग टास्क बताओ",
        "Pending critical tasks batao", "Kaunse critical tasks pending hain?",
    ],
    Intent.OPERATIONAL_RISKS: [
        "Show operational risks", "What are the event risks?",
        "इवेंट के जोखिम बताओ", "इवेंट में क्या समस्या है?",
        "Event risks batao", "Event mein kya risk hai?",
    ],
}


@pytest.mark.parametrize("phrase,intent", [
    (phrase, intent) for intent, phrases in COMMANDS.items() for phrase in phrases
] + [
    ("PLEASE, show EVENT readiness!", Intent.READINESS),
    ("Show readiness status", Intent.READINESS),
    ("इवेंट readiness status बताओ", Intent.READINESS),
    ("Show pending tasks for Production", Intent.PENDING),
    ("Show event progress for Goa Wedding", Intent.PROGRESS),
    ("Assign readiness status to Production by 5 PM today", Intent.CREATE),
    ("Mark readiness status as completed", Intent.COMPLETE),
    ("शो पेंडिंग क्रिटिकल टास्क्स।", Intent.CRITICAL_PENDING),
    ("इवेन्ट के जोखिम बताओ!", Intent.OPERATIONAL_RISKS),
    ("इवेंट रेडी है क्या?", Intent.READINESS),
    ("पेंडिंग क्रिटिकल टास्क बताओ", Intent.CRITICAL_PENDING),
    ("इवेंट रिस्क्स बताओ", Intent.OPERATIONAL_RISKS),
    ("Assign Stage readiness to Production by 5 PM today", Intent.CREATE),
    ("Mark event readiness as completed", Intent.COMPLETE),
    ("List pending tasks", Intent.PENDING),
    ("Show today's itinerary", Intent.ITINERARY),
    ("Report a risk", Intent.ISSUE),
    ("Report urgent issue: event readiness", Intent.ISSUE),
    ("Event risk review tomorrow", Intent.UNKNOWN),
    ("Don't show operational risks", Intent.UNKNOWN),
])
def test_transcript_contract_and_precedence(phrase, intent):
    instruction = classify(phrase)
    assert instruction.intent == intent
    assert instruction.value != "unsupported_scope"


def selected(client, event_id=1):
    assert client.post(f"/api/events/{event_id}/select").is_success


def add_task(db, title, *, event_id=1, team="production", due=NOW, status="open", priority="urgent", deleted=False):
    return db.execute(
        """INSERT INTO tasks(event_id,title,assigned_team_id,priority,due_at,status,created_at,deleted_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (event_id, title, team, priority, due.isoformat(), status, NOW.isoformat(),
         NOW.isoformat() if deleted else None),
    ).lastrowid


def add_issue(db, manager_id, title, *, event_id=1, team="production", status="open"):
    return db.execute(
        """INSERT INTO issues(event_id,reporter_user_id,team_id,title,description,priority,status,created_at)
           VALUES(?,?,?,?,?,'urgent',?,?)""",
        (event_id, manager_id, team, title, "Private issue detail", status, NOW.isoformat()),
    ).lastrowid


def result(client, command, language="en", **kwargs):
    response = voice(client, command, language=language, **kwargs)
    assert response.is_success, response.text
    data = response.json()
    assert data["kind"] == "result"
    assert "message" in data and "spoken" in data
    return data


@pytest.mark.parametrize("language,commands,empty", [
    ("en", ("Is the event ready?", "Show pending critical tasks", "Show operational risks"), "No overdue critical tasks"),
    ("hi", ("क्या इवेंट तैयार है?", "बाकी ज़रूरी काम बताओ", "इवेंट के जोखिम बताओ"), "कोई ज़रूरी काम"),
    ("hinglish", ("Event ready hai kya?", "Pending critical tasks batao", "Event risks batao"), "Koi overdue"),
])
def test_each_language_uses_dashboard_readiness_and_localized_empty_results(environment, language, commands, empty):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        selected(manager)
        readiness, pending, risks = [result(manager, command, language) for command in commands]
        assert readiness["readiness"] == snapshot(manager).json()["readiness"]
        assert readiness["readiness"]["status"] == "not_assessed"
        assert readiness["readiness"]["critical_progress_percent"] is None
        assert "None%" not in readiness["message"]
        assert pending["items"] == risks["items"] == []
        assert empty in risks["spoken"]


def test_voice_status_transitions_and_no_hypothetical_risks(environment):
    app, store, _, manager_id = environment
    with browser(app) as manager:
        assert login(manager).is_success
        selected(manager)
        with store.connect(write=True) as db:
            issue_id = add_issue(db, manager_id, "Unanswered load-in question")
        state = result(manager, "Is the event ready?")
        assert state["readiness"]["status"] == "needs_attention"
        assert "No tasks are designated critical" in state["message"] and "%" not in state["spoken"]
        assert manager.post(f"/api/events/1/issues/{issue_id}/resolve").is_success
        with store.connect(write=True) as db:
            task_id = add_task(db, "Check network", due=NOW+timedelta(hours=1))
        assert result(manager, "Is the event ready?")["readiness"]["status"] == "in_progress"
        assert result(manager, "Show operational risks")["items"] == []
        assert manager.patch(f"/api/events/1/tasks/{task_id}", json={"status": "completed", "version": 1}).is_success
        assert result(manager, "Is the event ready?")["readiness"]["status"] == "ready"


def test_list_order_risk_scope_and_no_leakage(environment):
    app, store, _, manager_id = environment
    with browser(app) as manager, browser(app) as member, browser(app) as guest:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        selected(manager)
        selected(member)
        other = event(manager, name="Private conference")
        templates(manager, other)
        member_id = member.get("/api/auth/session").json()["user"]["id"]
        with store.connect(write=True) as db:
            future = add_task(db, "Later load-in", due=NOW+timedelta(minutes=2))
            first = add_task(db, "Early supply check", due=(NOW-timedelta(minutes=1)).astimezone(timezone.utc))
            second = add_task(db, "Same deadline", due=NOW-timedelta(minutes=1))
            due_now = add_task(db, "Due now")
            add_task(db, "Deleted sign-off", deleted=True)
            add_task(db, "Hidden crew item", team="technical")
            add_task(db, "Other event task", event_id=other)
            add_issue(db, manager_id, "Own team issue")
            add_issue(db, member_id, "Own untagged issue", team=None)
            add_issue(db, manager_id, "Hidden crew issue", team="technical")
            add_issue(db, manager_id, "Other event issue", event_id=other)
            add_issue(db, manager_id, "Old issue", status="resolved")

        pending = result(member, "Pending critical tasks batao", "hinglish")
        assert [row["id"] for row in pending["items"]] == [first, second, due_now, future]
        assert [row["overdue"] for row in pending["items"]] == [True, True, False, False]
        assert all(set(row) == {"id", "title", "team", "due_at", "status", "kind", "overdue"} for row in pending["items"])
        assert "Later load-in" in pending["message"] and "Later load-in" not in pending["spoken"]
        risks = result(member, "इवेंट के जोखिम बताओ", "hi")
        assert [row["title"] for row in risks["items"]] == ["Early supply check", "Same deadline", "Own team issue"]
        summary = result(member, "Is the event ready?")
        assert summary["readiness"] == snapshot(member).json()["readiness"]
        assert (summary["scope"], summary["readiness"]["critical_total"], summary["readiness"]["urgent_open_issues"]) == ("team", 4, 1)
        for forbidden in ("Hidden crew", "Other event", "Old issue", "Own untagged", "Deleted sign-off", "technical", "Private issue detail"):
            assert all(forbidden not in str(reply) for reply in (risks, pending, summary))
        manager_summary = result(manager, "Show event readiness")
        assert (manager_summary["scope"], manager_summary["readiness"]["critical_total"],
                manager_summary["readiness"]["urgent_open_issues"]) == ("event", 5, 3)
        assert voice(member, "Show operational risks", event=other).status_code == 404
        assert voice(guest, "Show operational risks").status_code == 401


@pytest.mark.parametrize("phrase", [
    "Show event readiness for Goa Wedding",
    "Show pending critical tasks for the Technical team",
    "Show Technical pending critical tasks",
    "क्या गोवा इवेंट तैयार है?",
    "Production team ke pending critical tasks batao",
    "Goa wedding ke event risks batao",
    "What are the Hospitality team risks?",
    "Show pending critical Technical team tasks",
    "Show pending critical tasks for Technical team assign karo",
    "बाकी ज़रूरी काम बताओ गोवा इवेंट के लिए",
])
def test_unsupported_scope_is_read_only_and_returns_no_data(environment, phrase):
    app, _, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        selected(manager)
        proposal = voice(manager, "Assign Check badges to Production by 4 PM today").json()
        response = result(manager, phrase)
        assert response["items"] == [] and "readiness" not in response and "scope" not in response
        assert response["draft"] == proposal["draft"]
        assert "selected event" in response["message"] and "Technical" not in response["message"]


QUALIFIED_QUERIES = [
    ("Show pending critical tasks from Hospitality", "en", Intent.CRITICAL_PENDING),
    ("Show pending critical tasks from the other event", "en", Intent.CRITICAL_PENDING),
    ("Show readiness status for Goa Wedding", "en", Intent.READINESS),
    ("Show event readiness in Goa Wedding", "en", Intent.READINESS),
    ("Show operational risks of Goa Wedding", "en", Intent.OPERATIONAL_RISKS),
    ("Show pending critical tasks from Production", "en", Intent.CRITICAL_PENDING),
    ("हॉस्पिटैलिटी टीम से बाकी ज़रूरी काम बताओ", "hi", Intent.CRITICAL_PENDING),
    ("दूसरे इवेंट में बाकी ज़रूरी काम बताओ", "hi", Intent.CRITICAL_PENDING),
    ("शो रेडीनेस स्टेटस गोवा वेडिंग के लिए", "hi", Intent.READINESS),
    ("Goa Wedding mein pending critical tasks batao", "hinglish", Intent.CRITICAL_PENDING),
    ("Production team ke liye pending critical tasks batao", "hinglish", Intent.CRITICAL_PENDING),
    ("Hospitality team mein kya risk hai", "hinglish", Intent.OPERATIONAL_RISKS),
    ("Show operational risks of Unknown Wedding", "en", Intent.OPERATIONAL_RISKS),
]


@pytest.mark.parametrize("role", ["manager", "member"])
def test_qualified_intelligence_never_resolves_a_team_or_event(environment, role):
    app, store, _, manager_id = environment
    with browser(app) as manager, browser(app) as member, browser(app) as guest:
        assert login(manager).is_success
        assert enroll(member, invite(manager)).is_success
        other = event(manager)
        templates(manager, other)
        selected(manager)
        selected(member)
        with store.connect(write=True) as db:
            task_id = add_task(db, "Own team cue")
            add_task(db, "Private catering cue", team="hospitality")
            add_task(db, "Private venue cue", event_id=other)
            add_issue(db, manager_id, "Private catering issue", team="hospitality")
            add_issue(db, manager_id, "Private venue issue", event_id=other)
        client = manager if role == "manager" else member
        proposal = voice(client, f"Complete task #{task_id}")
        assert proposal.json()["kind"] == "confirm"
        draft = proposal.json()["draft"]

        def stored_state():
            with store.connect() as db:
                return tuple(tuple(map(tuple, db.execute(f"SELECT * FROM {table} ORDER BY rowid"))) for table in (
                    "selected_events", "tasks", "issues", "itinerary_items", "scoped_conversations", "scoped_receipts"
                ))

        before = stored_state()
        guidance = {"en": "selected event", "hi": "चुने हुए इवेंट", "hinglish": "selected event"}
        for phrase, language, intent in QUALIFIED_QUERIES:
            instruction = classify(phrase)
            assert (instruction.intent, instruction.value) == (intent, "unsupported_scope"), phrase
            response = result(client, phrase, language, confirmation=draft["confirmation_id"])
            assert set(response) == {"kind", "intent", "message", "spoken", "items", "draft"}, phrase
            assert response["intent"] == intent.value
            assert response["items"] == [] and response["draft"] == draft
            assert response["message"] == response["spoken"]
            assert guidance[language] in response["message"]
            assert all(label not in response["message"] for label in ("Production", "Hospitality", "Goa", "Unknown", "Private"))
        assert voice(guest, QUALIFIED_QUERIES[0][0]).status_code == 401
        csrf = client.headers.pop("x-csrf-token")
        try:
            assert voice(client, QUALIFIED_QUERIES[0][0]).status_code == 403
        finally:
            client.headers["x-csrf-token"] = csrf

        legacy = result(client, "Show pending tasks for Production")
        assert legacy["intent"] == Intent.PENDING
        assert "Own team cue" in legacy["message"] and "Private catering cue" not in legacy["message"]
        named_progress = voice(client, "Show event progress for Goa Wedding").json()
        if role == "manager":
            assert named_progress["intent"] == Intent.PROGRESS
            assert named_progress["kind"] == "result" and named_progress["message"].startswith("Goa Wedding")
        else:
            assert named_progress["kind"] == "unknown" and "Goa Wedding" not in named_progress["message"]
        assert result(client, "Show event readiness")["draft"] == draft
        assert stored_state() == before
        assert confirm(client, proposal).json()["kind"] == "completed"
        assert confirm(client, proposal).json()["kind"] == "info"


def test_new_queries_do_not_touch_drafts_receipts_or_mutation_data(environment):
    app, store, _, _ = environment
    with browser(app) as manager:
        assert login(manager).is_success
        selected(manager)
        proposal = voice(manager, "Assign Check badges to Production by 4 PM today")
        draft = proposal.json()["draft"]

        def stored_state():
            with store.connect() as db:
                return tuple(tuple(map(tuple, db.execute(f"SELECT * FROM {table}"))) for table in (
                    "tasks", "issues", "itinerary_items", "scoped_conversations", "scoped_receipts"
                ))

        before = stored_state()
        for phrase in ("Show event readiness", "Show pending critical tasks", "Show operational risks"):
            assert result(manager, phrase, confirmation=draft["confirmation_id"])["draft"] == draft
        assert stored_state() == before
        assert voice(manager, "Yes", confirmation="0"*32).json()["kind"] == "confirm"
        assert confirm(manager, proposal).json()["kind"] == "created"
        assert confirm(manager, proposal).json()["kind"] == "info"

        collecting = voice(manager, "Report a risk").json()
        assert collecting["draft"]["operation"] == "report_issue"
        assert result(manager, "Show operational risks")["draft"] == collecting["draft"]
        proposal = voice(manager, "Broken radio; Replacement needed").json()
        assert proposal["kind"] == "confirm" and proposal["draft"]["operation"] == "report_issue"


def test_selection_and_task_version_are_still_required(environment):
    app, store, _, _ = environment
    with browser(app) as manager, browser(app) as member:
        assert login(manager).is_success
        assert voice(manager, "Show event readiness").status_code == 409
        assert enroll(member, invite(manager)).is_success
        selected(member)
        with store.connect(write=True) as db:
            task_id = add_task(db, "Check lighting")
        proposal = voice(member, f"Complete task #{task_id}")
        draft = proposal.json()["draft"]
        assert result(member, "Show event readiness")["draft"] == draft
        assert manager.patch(f"/api/events/1/tasks/{task_id}", json={"priority": "normal", "version": 1}).is_success
        assert result(member, "Show operational risks")["draft"] == draft
        assert confirm(member, proposal).json()["kind"] == "info"
        assert next(row for row in snapshot(member).json()["tasks"] if row["id"] == task_id)["status"] == "open"

        other = event(manager, name="Second festival")
        workspace = "phase7-test-workspace"
        assert manager.post("/api/events/1/select", json={"workspace_id": workspace}).is_success
        assert turn(manager, workspace, other, "Show event readiness").status_code == 409
        assert turn(manager, workspace, 1, "Show event readiness").json()["kind"] == "result"
        assert turn(manager, workspace, 1, "Show today's itinerary").json()["intent"] == "today_itinerary"
        switch = turn(manager, workspace, 1, "Switch to Second festival")
        assert switch.json()["switch_event_id"] == other
        assert turn(manager, workspace, 1, "Show event readiness").status_code == 409
