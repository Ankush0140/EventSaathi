"""Event catalogue, archive and itinerary management."""

from datetime import date, datetime, time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .auth import event_access
from .event import IST
from .event_routes import NAME, TEAM_ID, require_team
from .store import Store

WORKSPACE_PATTERN = r"^[A-Za-z0-9_-]{12,80}$"
LEGACY_WORKSPACE = "legacy-workspace"


class WorkspaceSelection(BaseModel):
    workspace_id: str = Field(pattern=WORKSPACE_PATTERN)

Category = Literal["wedding", "corporate", "conference", "exhibition", "social", "other"]
EventStatus = Literal["upcoming", "active", "completed", "archived"]


class EventDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NAME
    venue: NAME
    city: NAME
    start_date: date
    end_date: date | None = None
    duration: NAME | None = None
    category: Category | None = None
    description: str = Field(default="", max_length=1500)
    status: EventStatus | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_date(cls, data):
        if isinstance(data, dict) and "event_date" in data and "start_date" not in data:
            data = dict(data)
            data["start_date"] = data.pop("event_date")
        return data

    def columns(self, previous=None):
        end = self.end_date or self.start_date
        if end < self.start_date:
            raise HTTPException(422, "End date must be on or after the start date.")
        days = (end - self.start_date).days + 1
        status = self.status or (previous["status"] if previous else "upcoming")
        category = self.category or (previous["category"] if previous else "other")
        description = (previous["description"] if previous and "description" not in self.model_fields_set
                       else self.description.strip())
        return (self.name, self.venue, self.city, self.duration or (f"{days}-day event"),
                self.start_date.isoformat(), end.isoformat(), category, description, status)


class ItineraryDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: NAME
    date: date
    starts: time
    ends: time
    location: NAME
    team_id: TEAM_ID
    notes: str = Field(default="", max_length=1500)

    def columns(self):
        if self.starts.tzinfo or self.ends.tzinfo or self.ends <= self.starts:
            raise HTTPException(422, "Use local times and an end time after the start time on the same day.")
        return (self.title, datetime.combine(self.date, self.starts, IST).isoformat(),
                datetime.combine(self.date, self.ends, IST).isoformat(), self.location,
                self.team_id, self.notes.strip())


def select_event(db, session, event_id, workspace=LEGACY_WORKSPACE, *, reset=False):
    scope = (session, workspace)
    current = db.execute("SELECT event_id FROM selected_events WHERE auth_session=? AND workspace_id=?", scope).fetchone()
    if reset or current is None or current["event_id"] != event_id:
        db.execute("DELETE FROM scoped_conversations WHERE auth_session=? AND workspace_id=?", scope)
        db.execute("DELETE FROM scoped_receipts WHERE auth_session=? AND workspace_id=?", scope)
        db.execute("""
            INSERT INTO selected_events (auth_session,workspace_id,event_id) VALUES (?,?,?)
            ON CONFLICT(auth_session,workspace_id) DO UPDATE SET event_id=excluded.event_id
        """, (*scope,event_id))


def clear_event_proposals(db, event_id):
    db.execute("DELETE FROM scoped_conversations WHERE event_id=?", (event_id,))
    db.execute("DELETE FROM scoped_receipts WHERE event_id=?", (event_id,))


def event_management_routes(store, auth, clock):
    router = APIRouter(prefix="/api/events")

    def access(db, request, event_id, *, manager=False, write=False, allow_archive=False):
        user, session = auth.identify(db, request, clock(), write=write)
        scope = event_access(db, event_id, user["id"], manager=manager)
        if write and not allow_archive:
            scope.require_writable()
        return scope, session

    @router.get("")
    def list_events(request: Request):
        with store.connect() as db:
            db.execute("BEGIN")
            user, _ = auth.identify(db, request, clock())
            return [dict(row) for row in db.execute("""
                SELECT e.id, e.name, e.venue, e.city, e.category, e.status, e.description,
                       e.event_date AS start_date, COALESCE(e.end_date,e.event_date) AS end_date,
                       m.role, m.team_id, COUNT(t.id) AS task_count,
                       COUNT(CASE WHEN t.status='completed' THEN 1 END) AS completed_count,
                       COUNT(CASE WHEN t.status='open' THEN 1 END) AS pending_count,
                       COUNT(DISTINCT t.assigned_team_id) AS assigned_team_count
                FROM event_memberships m JOIN events e ON e.id=m.event_id
                LEFT JOIN tasks t ON t.event_id=e.id AND t.deleted_at IS NULL
                    AND (m.role='manager' OR t.assigned_team_id=m.team_id)
                WHERE m.user_id=? AND m.revoked_at IS NULL
                GROUP BY e.id, m.role, m.team_id ORDER BY e.event_date DESC, e.id DESC
            """, (user["id"],))]

    @router.post("", status_code=201)
    def create_event(details: EventDetails, request: Request):
        with store.connect(write=True) as db:
            user, _ = auth.identify(db, request, clock(), write=True)
            if not db.execute("""
                SELECT 1 FROM event_memberships WHERE user_id = ? AND role = 'manager' AND revoked_at IS NULL
            """, (user["id"],)).fetchone():
                raise HTTPException(403, "Only managers can create events.")
            event_id = db.execute("""
                INSERT INTO events (name,venue,city,duration,event_date,end_date,category,description,status,time_zone)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (*details.columns(), IST.key)).lastrowid
            db.execute("INSERT INTO event_memberships (event_id,user_id,role) VALUES (?,?,'manager')",
                       (event_id, user["id"]))
        return {"id": event_id}

    @router.put("/{event_id}/details")
    def update_event(event_id: int, details: EventDetails, request: Request):
        with store.connect(write=True) as db:
            access(db, request, event_id, manager=True, write=True, allow_archive=True)
            previous = db.execute("SELECT category,description,status FROM events WHERE id=?", (event_id,)).fetchone()
            columns = details.columns(previous)
            if db.execute("""
                SELECT 1 FROM itinerary_items WHERE event_id=? AND removed_at IS NULL
                  AND substr(starts_at,1,10) NOT BETWEEN ? AND ?
            """, (event_id, columns[4], columns[5])).fetchone():
                raise HTTPException(409, "Move itinerary items inside the new event dates first.")
            db.execute("""UPDATE events SET name=?,venue=?,city=?,duration=?,event_date=?,end_date=?,
                          category=?,description=?,status=? WHERE id=?""", (*columns, event_id))
            if columns[-1] == "archived":
                clear_event_proposals(db, event_id)
        return {"id": event_id}

    @router.post("/{event_id}/archive")
    def archive(event_id: int, request: Request):
        with store.connect(write=True) as db:
            access(db, request, event_id, manager=True, write=True, allow_archive=True)
            db.execute("UPDATE events SET status='archived' WHERE id=?", (event_id,))
            clear_event_proposals(db, event_id)
        return {"id": event_id, "status": "archived"}

    @router.post("/{event_id}/select")
    def select(event_id: int, request: Request, selection: WorkspaceSelection | None = None):
        with store.connect(write=True) as db:
            _, session = access(db, request, event_id, write=True, allow_archive=True)
            select_event(db, session, event_id, selection.workspace_id if selection else LEGACY_WORKSPACE)
        return {"id": event_id}

    @router.get("/{event_id}/itinerary")
    def itinerary(event_id: int, request: Request):
        with store.connect() as db:
            db.execute("BEGIN")
            scope, _ = access(db, request, event_id)
            _, items = Store.read_itinerary(db, event_id, team_id=None if scope.manager else scope.team_id)
            return items

    def validate_item(db, event_id, details):
        day = details.date.isoformat()
        event = db.execute("SELECT event_date,COALESCE(end_date,event_date) AS end_date FROM events WHERE id=?",
                           (event_id,)).fetchone()
        if not event["event_date"] <= day <= event["end_date"]:
            raise HTTPException(422, "Itinerary date must fall within the event dates.")
        require_team(db, event_id, details.team_id)

    @router.post("/{event_id}/itinerary", status_code=201)
    def create_item(event_id: int, details: ItineraryDetails, request: Request):
        with store.connect(write=True) as db:
            access(db, request, event_id, manager=True, write=True)
            validate_item(db, event_id, details)
            position = db.execute(
                "SELECT COALESCE(MAX(position),0)+1 FROM itinerary_items WHERE event_id=?", (event_id,)
            ).fetchone()[0]
            db.execute("""INSERT INTO itinerary_items (event_id,position,title,starts_at,ends_at,location,team_id,notes)
                          VALUES (?,?,?,?,?,?,?,?)""", (event_id, position, *details.columns()))
        return {"id": position}

    @router.put("/{event_id}/itinerary/{position}")
    def update_item(event_id: int, position: int, details: ItineraryDetails, request: Request):
        with store.connect(write=True) as db:
            access(db, request, event_id, manager=True, write=True)
            validate_item(db, event_id, details)
            result = db.execute("""UPDATE itinerary_items SET title=?,starts_at=?,ends_at=?,location=?,team_id=?,notes=?
                                WHERE event_id=? AND position=? AND removed_at IS NULL""",
                                (*details.columns(), event_id, position))
            if not result.rowcount:
                raise HTTPException(404, "Itinerary item not found.")
        return {"id": position}

    @router.delete("/{event_id}/itinerary/{position}")
    def remove_item(event_id: int, position: int, request: Request):
        with store.connect(write=True) as db:
            access(db, request, event_id, manager=True, write=True)
            result = db.execute("UPDATE itinerary_items SET removed_at=? WHERE event_id=? AND position=? AND removed_at IS NULL",
                                (clock().isoformat(), event_id, position))
            if not result.rowcount:
                raise HTTPException(404, "Itinerary item not found.")
        return {"id": position}

    return router
