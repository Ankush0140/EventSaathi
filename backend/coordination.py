"""Task execution, issues and their durable notification side effects."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .auth import event_access
from .event import IST
from .store import Store

Priority = Literal["low", "normal", "high", "urgent"]
ExecutionStatus = Literal["pending", "in_progress", "completed"]
URGENT_PRIORITY = "urgent"
COMPLETED_TASK_STATUS = "completed"
OPEN_ISSUE_STATUS = "open"


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    team_id: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    assignee_user_id: int | None = Field(default=None, gt=0)
    status: ExecutionStatus | None = None
    priority: Priority | None = None
    due_at: datetime | None = None

    @model_validator(mode="after")
    def check_fields(self):
        fields = self.model_fields_set - {"version", "assignee_user_id"}
        if not (fields or "assignee_user_id" in self.model_fields_set):
            raise ValueError("Provide at least one task change.")
        if any(getattr(self, field) is None for field in fields):
            raise ValueError("Task details cannot be null.")
        if self.title is not None:
            self.title = self.title.strip()
            if not self.title:
                raise ValueError("Enter a task name.")
        if self.due_at and self.due_at.utcoffset() is None:
            raise ValueError("Deadline must include a time zone.")
        return self


class IssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=500)
    team_id: str | None = Field(default=None, max_length=80)
    priority: Priority = "normal"


def notify(db, event_id, recipient_ids, key, message, moment):
    db.executemany("""
        INSERT INTO notifications(event_id,user_id,dedupe_key,message,created_at) VALUES (?,?,?,?,?)
        ON CONFLICT(event_id,user_id,dedupe_key) DO NOTHING
    """, ((event_id, user, key, message, moment) for user in recipient_ids))


def recipients(db, event_id, team_id=None, assignee=None):
    if team_id is None:
        query, parameters = "m.role='manager'", ()
    else:
        query, parameters = "m.role='member' AND m.team_id=? AND (? IS NULL OR m.user_id=?)", (team_id, assignee, assignee)
    return {row[0] for row in db.execute(f"""
        SELECT m.user_id FROM event_memberships m JOIN users u ON u.id=m.user_id
        WHERE m.event_id=? AND m.revoked_at IS NULL AND u.disabled_at IS NULL AND {query}
    """, (event_id, *parameters))}


def read_task(db, access, task_id):
    row = db.execute("""
        SELECT * FROM tasks WHERE event_id=? AND id=? AND deleted_at IS NULL
          AND (? IS NULL OR assigned_team_id=?)
    """, (access.event_id, task_id, None if access.manager else access.team_id, access.team_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Task not found.")
    return row


def verify_version(task, version):
    if task["version"] != version:
        raise HTTPException(409, "That task changed. Reload the latest version and review your changes.")


def validate_assignment(db, event_id, team_id, assignee):
    if not db.execute("SELECT 1 FROM teams WHERE event_id=? AND id=?", (event_id, team_id)).fetchone():
        raise HTTPException(404, "Team not found in this event.")
    if assignee is not None and not db.execute("""
        SELECT 1 FROM event_memberships m JOIN users u ON u.id=m.user_id
        WHERE m.event_id=? AND m.user_id=? AND m.team_id=? AND m.role='member'
          AND m.revoked_at IS NULL AND u.disabled_at IS NULL
    """, (event_id, assignee, team_id)).fetchone():
        raise HTTPException(422, "Assignee must be an active member of this event and team.")


def task_alerts(db, event_id, task_id, moment, previous=None):
    current = db.execute("SELECT * FROM tasks WHERE event_id=? AND id=?", (event_id, task_id)).fetchone()
    scope = f'task:{task_id}:{current["version"]}'
    team, assignee = current["assigned_team_id"], current["assignee_user_id"]
    audience = recipients(db, event_id, team, assignee)
    if previous is None:
        notify(db, event_id, audience, scope + ":assigned", "A new task was assigned to you or your team.", moment)
    elif (previous["assigned_team_id"], previous["assignee_user_id"]) != (team, assignee):
        old = recipients(db, event_id, previous["assigned_team_id"], previous["assignee_user_id"])
        notify(db, event_id, old - audience, scope + ":removed", "A task was reassigned away from you or your team.", moment)
        notify(db, event_id, audience, scope + ":reassigned", "A task was reassigned to you or your team.", moment)
    if previous is not None and current["due_at"] != previous["due_at"]:
        notify(db, event_id, audience, scope + ":deadline", "A task deadline changed.", moment)
    if current["priority"] == URGENT_PRIORITY and (previous is None or previous["priority"] != URGENT_PRIORITY
                                           or (previous["assigned_team_id"], previous["assignee_user_id"]) != (team, assignee)):
        notify(db, event_id, audience, scope + ":urgent", "Check your task board for an urgent task.", moment)


def is_overdue(task, now):
    return (
        task["status"] != COMPLETED_TASK_STATUS
        and datetime.fromisoformat(task["due_at"]).astimezone(IST) < now.astimezone(IST)
    )


def update_status(db, access, task, status, now):
    if not access.may_complete(task["assigned_team_id"], task["assignee_user_id"]):
        raise HTTPException(403, "You cannot update this task.")
    if not access.manager and (status == "pending" or task["status"] == "completed"):
        raise HTTPException(403, "Only a manager can reopen or reset this task.")
    completed = status == COMPLETED_TASK_STATUS
    moment = now.isoformat()
    db.execute("""UPDATE tasks SET status=?,in_progress=?,completed_at=?,version=version+1
                  WHERE event_id=? AND id=?""",
               ("completed" if completed else "open", int(status == "in_progress"), moment if completed else None,
                access.event_id, task["id"]))
    Store.record_activity(db, access.event_id, task["id"], "completed" if completed else "edited",
                          moment, actor_user_id=access.user_id, detail=None if completed else status)
    if completed:
        audience = recipients(db, access.event_id) | recipients(db, access.event_id, task["assigned_team_id"],
                                                                 task["assignee_user_id"])
        notify(db, access.event_id, audience - {access.user_id}, f'task:{task["id"]}:{task["version"] + 1}:completed',
               f'Task “{task["title"]}” was completed.', moment)


def delete_task(db, access, task, now):
    db.execute("UPDATE tasks SET deleted_at=?,version=version+1 WHERE event_id=? AND id=?",
               (now.isoformat(), access.event_id, task["id"]))
    Store.record_activity(db, access.event_id, task["id"], "deleted", now.isoformat(), actor_user_id=access.user_id)


def create_issue(db, access, details, now):
    access.require_writable()
    if details.team_id and not db.execute("SELECT 1 FROM teams WHERE event_id=? AND id=?",
                                          (access.event_id, details.team_id)).fetchone():
        raise HTTPException(404, "Team not found in this event.")
    if details.team_id and not access.manager and details.team_id != access.team_id:
        raise HTTPException(403, "You can report an issue for your own team or leave the team blank.")
    moment = now.isoformat()
    issue_id = db.execute("""INSERT INTO issues(event_id,reporter_user_id,team_id,title,description,priority,created_at)
                             VALUES (?,?,?,?,?,?,?)""",
                          (access.event_id, access.user_id, details.team_id, details.title, details.description,
                           details.priority, moment)).lastrowid
    if details.priority == URGENT_PRIORITY:
        notify(db, access.event_id, recipients(db, access.event_id), f"issue:{issue_id}:reported",
               "An urgent execution issue was reported.", moment)
    return issue_id


def coordination_routes(store, auth, clock):
    router = APIRouter(prefix="/api/events")

    @router.patch("/{event_id}/tasks/{task_id}")
    def change_task(event_id: int, task_id: int, details: TaskUpdate, request: Request):
        now = clock()
        with store.connect(write=True) as db:
            user, _ = auth.identify(db, request, now, write=True)
            access = event_access(db, event_id, user["id"])
            access.require_writable()
            fields = details.model_fields_set - {"version", "status"}
            if fields and not access.manager:
                raise HTTPException(403, "Only a manager can edit task details or assignment.")
            task = read_task(db, access, task_id)
            if not access.may_complete(task["assigned_team_id"], task["assignee_user_id"]):
                raise HTTPException(403, "You cannot update this task.")
            verify_version(task, details.version)
            team = details.team_id or task["assigned_team_id"]
            assignee = task["assignee_user_id"] if team == task["assigned_team_id"] else None
            if "assignee_user_id" in fields:
                assignee = details.assignee_user_id
            assignment_changed = (team, assignee) != (task["assigned_team_id"], task["assignee_user_id"])
            if assignment_changed:
                validate_assignment(db, event_id, team, assignee)
            status = "in_progress" if task["in_progress"] else "completed" if task["status"] == "completed" else "pending"
            status_changed = details.status is not None and details.status != status
            deadline = details.due_at.astimezone(IST).isoformat() if details.due_at else task["due_at"]
            values = {"title": details.title or task["title"], "due_at": deadline, "priority": details.priority or task["priority"]}
            labels = {"title": "edited", "due_at": "deadline_changed", "priority": "priority_changed"}
            actions = [labels[field] for field, value in values.items() if value != task[field]]
            if assignment_changed:
                actions.append("reassigned")
            if actions:
                db.execute("""UPDATE tasks SET title=?,due_at=?,priority=?,assigned_team_id=?,assignee_user_id=?,
                              version=version+? WHERE event_id=? AND id=?""",
                           (*values.values(), team, assignee, int(not status_changed), event_id, task_id))
                for label in actions:
                    Store.record_activity(db, event_id, task_id, "edited", now.isoformat(), actor_user_id=access.user_id, detail=label)
            if status_changed:
                current = read_task(db, access, task_id) if actions else task
                update_status(db, access, current, details.status, now)
            if actions:
                task_alerts(db, event_id, task_id, now.isoformat(), task)
            return {"id": task_id, "version": task["version"] + int(bool(actions) or status_changed)}

    @router.delete("/{event_id}/tasks/{task_id}")
    def remove_task(event_id: int, task_id: int, request: Request, version: int):
        now = clock()
        with store.connect(write=True) as db:
            user, _ = auth.identify(db, request, now, write=True)
            access = event_access(db, event_id, user["id"], manager=True)
            access.require_writable()
            task = read_task(db, access, task_id)
            verify_version(task, version)
            delete_task(db, access, task, now)
        return {"id": task_id, "version": version + 1}

    @router.post("/{event_id}/notifications/{item_id}/read")
    def mark_read(event_id: int, item_id: int, request: Request):
        now = clock()
        with store.connect(write=True) as db:
            user, _ = auth.identify(db, request, now, write=True)
            event_access(db, event_id, user["id"])
            result = db.execute("""UPDATE notifications SET read_at=COALESCE(read_at,?)
                                  WHERE id=? AND event_id=? AND user_id=?""", (now.isoformat(), item_id, event_id, user["id"]))
            if not result.rowcount:
                raise HTTPException(404, "Notification not found.")
        return {"ok": True}

    @router.post("/{event_id}/issues/{issue_id}/resolve")
    def resolve_issue(event_id: int, issue_id: int, request: Request):
        now = clock()
        with store.connect(write=True) as db:
            user, _ = auth.identify(db, request, now, write=True)
            access = event_access(db, event_id, user["id"], manager=True)
            access.require_writable()
            row = db.execute("SELECT status FROM issues WHERE id=? AND event_id=?", (issue_id, event_id)).fetchone()
            if row is None:
                raise HTTPException(404, "Issue not found.")
            if row["status"] == OPEN_ISSUE_STATUS:
                db.execute("""UPDATE issues SET status='resolved',resolved_at=?,resolved_by=?
                              WHERE id=? AND event_id=?""", (now.isoformat(), user["id"], issue_id, event_id))
        return {"ok": True}

    return router
