from contextlib import asynccontextmanager
from datetime import datetime
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .accounts import account_routes
from .auth import AuthConfig, dummy_hash
from .coordination import coordination_routes
from .event import IST
from .event_management import event_management_routes
from .event_routes import event_routes
from .store import Store
from .voice_routes import voice_routes

ROOT = Path(__file__).resolve().parent.parent


def create_app(db_path=None, clock=None, static_directory=None, *, auth_mode=None):
    store = Store(db_path or os.environ.get("EVENTSAATHI_DB", ROOT / "data" / "eventsaathi.sqlite3"))
    auth = AuthConfig(auth_mode or os.environ.get("EVENTSAATHI_AUTH_MODE", "https"))
    get_time = clock or (lambda: datetime.now(IST))

    def current_time():
        return get_time().astimezone(IST)

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize(current_time())
        dummy_hash()
        yield

    app = FastAPI(title="EventSaathi", version="2.0.0", lifespan=lifespan)
    app.middleware("http")(auth.enforce)
    app.include_router(account_routes(store, auth, current_time))
    app.include_router(event_routes(store, auth, current_time))
    app.include_router(event_management_routes(store, auth, current_time))
    app.include_router(voice_routes(store, auth, current_time))
    app.include_router(coordination_routes(store, auth, current_time))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        # Validation failures must not echo submitted passwords or enrollment codes.
        fields = [{"loc": error["loc"], "type": error["type"]} for error in exc.errors()]
        return JSONResponse({"detail": "Check the submitted fields.", "fields": fields}, status_code=422)

    @app.get("/api/health")
    def health():
        with store.connect() as db:
            db.execute("SELECT id FROM events LIMIT 1").fetchone()
        return {"status": "ok"}

    dist = Path(static_directory or ROOT / "dist")
    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def home():
            return FileResponse(dist / "index.html")

    return app


app = create_app()
