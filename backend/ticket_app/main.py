import os

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, bookings, events
from .db import database_setting, init_db
from .setup_data import seed_events


def create_app(database_path, secret):
    app = FastAPI(title="BookEase | Event Ticket Booking")
    init_db(database_path)
    app.state.database_path = database_path
    app.state.secret = secret
    app.include_router(auth.router)
    app.include_router(events.router)
    app.include_router(bookings.router)
    app.add_exception_handler(RequestValidationError, validation_error)
    return app


async def validation_error(request: Request, error: RequestValidationError):
    fields = [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]
    return JSONResponse(status_code=422, content={"detail": fields})


def create_default_app():
    secret = os.environ.get("TICKET_SECRET", "")
    if len(secret.encode()) < 32:
        raise RuntimeError("Set TICKET_SECRET to a random value of at least 32 bytes.")
    database = database_setting()
    app = create_app(database, secret)
    if os.environ.get("TICKET_SEED_EVENTS") == "1":
        seed_events(database)
    frontend_dir = os.environ.get("TICKET_FRONTEND_DIR")
    if frontend_dir:
        app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
    return app
