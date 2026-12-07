"""Event management and team enrollment for authorised managers."""

import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .auth import digest, event_access, new_token, timestamp, username_key
from .coordination import read_task, task_alerts, verify_version
from .parser import clean
from .store import Store

NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
TEAM_ID = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
ALIAS = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
INVITE_MINUTES = 30
STARTER_TEAMS = {
    "production": ("Production", "प्रोडक्शन", "production team", "प्रोडक्शन टीम"),
    "decor": ("Decor", "सजावट", "decoration team", "decor team", "डेकोर टीम"),
    "logistics": ("Logistics", "लॉजिस्टिक्स", "logistics team", "लॉजिस्टिक्स टीम"),
    "hospitality": ("Hospitality", "आतिथ्य", "hospitality team", "हॉस्पिटैलिटी टीम"),
    "entertainment": ("Entertainment", "मनोरंजन", "entertainment team", "मनोरंजन टीम"),
    "photography": ("Photography", "फोटोग्राफी", "photography team", "फोटोग्राफी टीम"),
    "operations": ("Operations", "संचालन", "operations team", "ऑपरेशन्स टीम"),
    "security": ("Security", "सुरक्षा", "security team", "सिक्योरिटी टीम"),
}


class TeamDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NAME
    lead: str = Field(default="", max_length=80)
    role: str = Field(default="", max_length=80)
    hindi_name: str = Field(default="", max_length=80)
    aliases: list[ALIAS] | None = Field(default=None, max_length=16)


class MembershipDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["manager", "member"]
    team_id: TEAM_ID | None = None
    active: bool = True


class EnrollmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team_id: TEAM_ID
    target_username: str | None = Field(default=None, max_length=40)


class TaskAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team_id: TEAM_ID
    assignee_user_id: int | None = Field(default=None, gt=0)
    version: int = Field(ge=1)


def require_team(db, event_id, team_id):
    if not db.execute("SELECT id FROM teams WHERE event_id = ? AND id = ?", (event_id, team_id)).fetchone():
        raise HTTPException(404, "Team not found in this event.")


def event_routes(store, auth, clock):
    router = APIRouter(prefix="/api/events")

    def access(db, request, event_id, now, *, manager=False, write=False):
        user, _ = auth.identify(db, request, now, write=write)
        scope = event_access(db, event_id, user["id"], manager=manager)
        if write:
            scope.require_writable()
        return scope

    @router.get("/{event_id}/teams")
    def list_teams(event_id: int, request: Request):
        with store.connect() as db:
            db.execute("BEGIN")
            access(db, request, event_id, clock(), manager=True)
            catalog = Store.team_catalog(db, event_id)
            return [{**dict(row), "aliases": catalog[row["id"]]["aliases"]} for row in db.execute("""
                SELECT id,name,hindi_name,lead,role FROM teams WHERE event_id=? ORDER BY name,id
            """, (event_id,))]

    @router.post("/{event_id}/team-templates")
    def import_templates(event_id: int, request: Request):
        created = []
        with store.connect(write=True) as db:
            access(db, request, event_id, clock(), manager=True, write=True)
            for key, (name,hindi,*aliases) in STARTER_TEAMS.items():
                changed = db.execute("""
                    INSERT INTO teams(event_id,id,name,hindi_name) VALUES (?,?,?,?)
                    ON CONFLICT DO NOTHING
                """, (event_id,key,name,hindi))
                if changed.rowcount:
                    created.append(key)
                    entries = {clean(value).casefold(): clean(value) for value in (key,name,hindi,*aliases)}
                    db.executemany("""
                        INSERT INTO team_aliases(event_id,team_id,alias,alias_key) VALUES (?,?,?,?)
                        ON CONFLICT(event_id,alias_key) DO NOTHING
                    """, ((event_id,key,alias,alias_key) for alias_key,alias in entries.items()))
        return {"created": created}

    @router.put("/{event_id}/teams/{team_id}")
    def save_team(event_id: int, team_id: TEAM_ID, team: TeamDetails, request: Request):
        with store.connect(write=True) as db:
            access(db, request, event_id, clock(), manager=True, write=True)
            prior = team.aliases
            if prior is None:
                prior = [row[0] for row in db.execute(
                    "SELECT alias FROM team_aliases WHERE event_id = ? AND team_id = ?", (event_id, team_id)
                )]
            aliases = {clean(value).casefold(): clean(value)
                       for value in (team_id, team.name, team.hindi_name, *prior) if clean(value)}
            try:
                db.execute("""
                    INSERT INTO teams (event_id, id, name, lead, role, hindi_name)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_id, id) DO UPDATE SET name = excluded.name, lead = excluded.lead,
                        role = excluded.role, hindi_name = excluded.hindi_name
                """, (event_id, team_id, team.name, team.lead, team.role, team.hindi_name))
                db.execute("DELETE FROM team_aliases WHERE event_id = ? AND team_id = ?", (event_id, team_id))
                db.executemany("INSERT INTO team_aliases (event_id, team_id, alias, alias_key) VALUES (?, ?, ?, ?)",
                               ((event_id, team_id, alias, key) for key, alias in aliases.items()))
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "That team name or alias is already in use in this event.") from error
        return {"id": team_id}

    @router.get("/{event_id}/members")
    def list_members(event_id: int, request: Request):
        with store.connect() as db:
            db.execute("BEGIN")
            access(db, request, event_id, clock(), manager=True)
            return [dict(row) for row in db.execute("""
                SELECT users.id, users.display_name, users.username, membership.role, membership.team_id,
                       (membership.revoked_at IS NULL AND users.disabled_at IS NULL) AS active
                FROM event_memberships AS membership JOIN users ON users.id = membership.user_id
                WHERE event_id = ? ORDER BY users.display_name, users.id
            """, (event_id,))]

    @router.put("/{event_id}/members/{target_id}")
    def update_member(event_id: int, target_id: int, details: MembershipDetails, request: Request):
        now = clock()
        with store.connect(write=True) as db:
            actor = access(db, request, event_id, now, manager=True, write=True)
            if target_id == actor.user_id:
                raise HTTPException(409, "Another manager must change your membership.")
            if details.role == "member" and details.team_id is None:
                raise HTTPException(422, "Team members need an event team.")
            if details.team_id:
                require_team(db, event_id, details.team_id)
            parameters = (details.role, details.team_id, None if details.active else timestamp(now), event_id, target_id)
            try:
                changed = db.execute("""
                    UPDATE event_memberships SET role=?, team_id=?, revoked_at=? WHERE event_id=? AND user_id=?
                """, parameters)
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "Reassign this member's tasks before changing the team.") from error
            if changed.rowcount != 1:
                raise HTTPException(404, "Member not found in this event.")
            db.execute("DELETE FROM scoped_conversations WHERE event_id = ? AND user_id = ?", (event_id, target_id))
            db.execute("DELETE FROM scoped_receipts WHERE event_id = ? AND user_id = ?", (event_id, target_id))
            if not details.active or details.role != "manager":
                db.execute("DELETE FROM enrollment_codes WHERE event_id = ? AND issued_by = ? AND consumed_at IS NULL",
                           (event_id, target_id))
        return {"ok": True}

    @router.post("/{event_id}/enrollment-codes", status_code=201)
    def enrollment_code(event_id: int, payload: EnrollmentRequest, request: Request):
        now = clock()
        instant = int(now.timestamp())
        expires = instant + INVITE_MINUTES * 60
        try:
            target = username_key(payload.target_username) if payload.target_username is not None else None
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        with store.connect(write=True) as db:
            actor = access(db, request, event_id, now, manager=True, write=True)
            require_team(db, event_id, payload.team_id)
            db.execute("DELETE FROM enrollment_codes WHERE expires_at <= ?", (instant,))
            code = new_token()
            db.execute("""
                INSERT INTO enrollment_codes (code_hash, event_id, team_id, issued_by, expires_at, target_username)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (digest(code), event_id, payload.team_id, actor.user_id, expires, target))
        return {"code": code, "expires_in": INVITE_MINUTES * 60}

    @router.get("/{event_id}/tasks")
    def list_tasks(event_id: int, request: Request):
        with store.connect() as db:
            db.execute("BEGIN")
            actor = access(db, request, event_id, clock())
            return Store.read_tasks(db, event_id, team_id=None if actor.manager else actor.team_id, include_version=True)

    @router.put("/{event_id}/tasks/{task_id}/assignment")
    def assign_task(event_id: int, task_id: int, assignment: TaskAssignment, request: Request):
        now = clock()
        with store.connect(write=True) as db:
            actor = access(db, request, event_id, now, manager=True, write=True)
            require_team(db, event_id, assignment.team_id)
            if assignment.assignee_user_id is not None and not db.execute("""
                SELECT 1 FROM event_memberships JOIN users ON users.id = event_memberships.user_id
                WHERE event_id = ? AND user_id = ? AND team_id = ? AND role='member'
                  AND revoked_at IS NULL AND users.disabled_at IS NULL
            """, (event_id, assignment.assignee_user_id, assignment.team_id)).fetchone():
                raise HTTPException(422, "Assignee must be an active member of this event and team.")
            row = read_task(db, actor, task_id)
            verify_version(row, assignment.version)
            if (row["assigned_team_id"], row["assignee_user_id"]) == (assignment.team_id, assignment.assignee_user_id):
                return {"id": task_id, "version": row["version"]}
            db.execute("""
                UPDATE tasks SET assigned_team_id = ?, assignee_user_id = ?, version = version + 1
                WHERE event_id = ? AND id = ?
            """, (assignment.team_id, assignment.assignee_user_id, event_id, task_id))
            Store.record_activity(db, event_id, task_id, "edited", now.isoformat(), actor_user_id=actor.user_id,
                                  detail="assigned" if row["assignee_user_id"] is None and row["assigned_team_id"] == assignment.team_id else "reassigned")
            task_alerts(db, event_id, task_id, now.isoformat(), row)
        return {"id": task_id, "version": assignment.version + 1}

    return router
