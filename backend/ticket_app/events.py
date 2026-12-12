from datetime import datetime, timezone
from decimal import Decimal
from secrets import token_hex
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, field_validator

from .auth import current_user, event_manager
from .db import connect, is_postgres, is_unique_violation


router = APIRouter(prefix="/api/events", tags=["Events"])
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Price = Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=2)]
SeatCount = Annotated[int, Field(strict=True, ge=1, le=1_000_000)]


class EventDetails(BaseModel):
    code: ShortText
    name: ShortText
    venue: ShortText
    category: ShortText
    starts_at: AwareDatetime
    ticket_price: Price
    banner_image_url: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=2048)] = None

    @field_validator("banner_image_url")
    @classmethod
    def validate_banner_image_url(cls, value):
        if value is None or value == "":
            return None
        from urllib.parse import urlsplit

        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Banner image must be a valid http or https URL.")
        return value


class EventInput(EventDetails):
    seats_available: int = Field(strict=True, ge=0, le=1_000_000)


class EventUpdate(EventDetails):
    seats_available: int | None = Field(default=None, strict=True, ge=0, le=1_000_000)


class AddSeats(BaseModel):
    seats: SeatCount


class ShowtimeInput(BaseModel):
    starts_at: AwareDatetime
    ticket_price: Price
    seats_available: int = Field(strict=True, ge=0, le=1_000_000)


class ShowtimeUpdate(ShowtimeInput):
    seats_available: int | None = Field(default=None, strict=True, ge=0, le=1_000_000)


def utc_text(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def now_text():
    return utc_text(datetime.now(timezone.utc))


def event_view(row):
    event = dict(row)
    event["ticket_price"] = event.pop("price_cents") / 100
    del event["deleted_at"]
    return event


def event_values(event):
    return (
        event.code.upper(), event.name, event.venue, event.category,
        utc_text(event.starts_at), int(event.ticket_price * 100), event.seats_available,
        event.banner_image_url,
    )


@router.post("", status_code=201)
def create_event(event: EventInput, request: Request, user=Depends(event_manager)):
    try:
        with connect(request.app.state.database_path, write=True) as db:
            row = db.execute(
                """INSERT INTO events (code, name, venue, category, starts_at, price_cents, seats_available, banner_image_url)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                event_values(event),
            ).fetchone()
            if user["role"] == "organizer":
                db.execute("INSERT INTO event_owners (event_id, account_id) VALUES (?, ?)",
                           (row["id"], user["id"]))
    except Exception as error:
        if not is_unique_violation(error):
            raise
        raise HTTPException(409, "That event code is already in use.") from error
    return event_view(row)


def find_events(path, conditions, values, *, include_past=False, grouped=False):
    if not include_past:
        conditions = [" AND starts_at > ?", *conditions]
        values = [now_text(), *values]
    statement = (
        "SELECT events.*, event_showtimes.event_id AS parent_id, "
        "(SELECT code FROM events AS root WHERE root.id = event_showtimes.event_id) AS parent_code FROM events "
        "LEFT JOIN event_showtimes ON events.id = event_showtimes.showtime_id WHERE deleted_at IS NULL"
        + "".join(conditions) + " ORDER BY starts_at, id"
    )
    with connect(path) as db:
        rows = [event_view(row) for row in db.execute(statement, values)]
    if not grouped:
        for row in rows:
            row.pop("parent_code")
        return rows
    groups = {}
    for row in rows:
        root_id = row.pop("parent_id") or row["id"]
        row["code"] = row.pop("parent_code") or row["code"]
        if root_id not in groups:
            groups[root_id] = {**row, "id": root_id, "showtime_count": 1}
        else:
            card = groups[root_id]
            card["showtime_count"] += 1
            card["seats_available"] += row["seats_available"]
            card["ticket_price"] = min(card["ticket_price"], row["ticket_price"])
    return list(groups.values())


def contains_pattern(value):
    value = value.strip()
    if not value:
        return None
    escaped = value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


@router.get("")
def list_events(request: Request, include_past: bool = False, grouped: bool = False, user=Depends(current_user)):
    if include_past:
        event_manager(user)
        if user["role"] == "organizer":
            return find_events(request.app.state.database_path, [
                " AND COALESCE(event_showtimes.event_id, events.id) IN "
                "(SELECT event_id FROM event_owners WHERE account_id = ?)",
            ], [user["id"]], include_past=True, grouped=grouped)
    return find_events(request.app.state.database_path, [], [], include_past=include_past, grouped=grouped)


@router.get("/saved")
def list_saved_events(request: Request, grouped: bool = False, user=Depends(current_user)):
    return find_events(request.app.state.database_path, [
        " AND COALESCE(event_showtimes.event_id, events.id) IN (SELECT event_id FROM saved_events WHERE user_id = ?)",
    ], [user["id"]], grouped=grouped)


@router.get("/{event_id}/showtimes")
def list_showtimes(event_id: int, request: Request, user=Depends(current_user)):
    return find_events(request.app.state.database_path, [
        " AND COALESCE(event_showtimes.event_id, events.id) = ?",
    ], [event_id])


def lock_schedule(db, path, event_id, user, *, allow_showtime=False):
    if allow_showtime:
        showing = db.execute("SELECT event_id FROM event_showtimes WHERE showtime_id = ?",
                             (event_id,)).fetchone()
        if showing:
            event_id = showing["event_id"]
    lock = " FOR UPDATE" if is_postgres(path) else ""
    parent = db.execute(
        """SELECT * FROM events WHERE id = ? AND deleted_at IS NULL
           AND id NOT IN (SELECT showtime_id FROM event_showtimes)""" + lock,
        (event_id,),
    ).fetchone()
    if parent is None:
        raise HTTPException(404, "Event not found.")
    if user["role"] == "organizer" and db.execute(
        "SELECT 1 FROM event_owners WHERE event_id = ? AND account_id = ?", (event_id, user["id"]),
    ).fetchone() is None:
        raise HTTPException(403, "You can only manage your organization’s events.")
    return parent


def validate_showtime(db, event_id, starts_at, exclude_id=0):
    if starts_at <= now_text():
        raise HTTPException(422, "Choose a future date and time.")
    duplicate = db.execute(
        """SELECT events.id FROM events LEFT JOIN event_showtimes ON events.id = event_showtimes.showtime_id
           WHERE COALESCE(event_showtimes.event_id, events.id) = ?
             AND starts_at = ? AND deleted_at IS NULL AND events.id <> ?""",
        (event_id, starts_at, exclude_id),
    ).fetchone()
    if duplicate:
        raise HTTPException(409, "A showing already starts at that time.")


def insert_showtime(db, parent, starts_at, price_cents, capacity, *, code=None):
    row = db.execute(
        """INSERT INTO events (code, name, venue, category, starts_at, price_cents, seats_available, banner_image_url)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *""",
        (code or f"SHOW-{token_hex(8).upper()}", parent["name"], parent["venue"], parent["category"],
         starts_at, price_cents, capacity, parent["banner_image_url"]),
    ).fetchone()
    db.execute("INSERT INTO event_showtimes (showtime_id, event_id) VALUES (?, ?)", (row["id"], parent["id"]))
    return event_view(row)


@router.post("/{event_id}/showtimes", status_code=201)
def create_showtime(event_id: int, data: ShowtimeInput, request: Request, user=Depends(event_manager)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        parent = lock_schedule(db, path, event_id, user)
        starts_at = utc_text(data.starts_at)
        validate_showtime(db, event_id, starts_at)
        return insert_showtime(db, parent, starts_at, int(data.ticket_price * 100), data.seats_available)


@router.put("/{event_id}/showtimes/{showtime_id}")
def update_showtime(event_id: int, showtime_id: int, data: ShowtimeUpdate, request: Request,
                    user=Depends(event_manager)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        lock_schedule(db, path, event_id, user)
        starts_at = utc_text(data.starts_at)
        validate_showtime(db, event_id, starts_at, showtime_id)
        row = db.execute(
            """UPDATE events SET starts_at = ?, price_cents = ?, seats_available = COALESCE(?, seats_available)
               WHERE deleted_at IS NULL AND id IN
                 (SELECT showtime_id FROM event_showtimes WHERE event_id = ? AND showtime_id = ?)
               RETURNING *""",
            (starts_at, int(data.ticket_price * 100), data.seats_available, event_id, showtime_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Showing not found.")
        return event_view(row)


@router.put("/{event_id}/saved", status_code=204)
def save_for_later(event_id: int, request: Request, user=Depends(current_user)):
    with connect(request.app.state.database_path, write=True) as db:
        if db.execute("SELECT id FROM events WHERE id = ? AND deleted_at IS NULL", (event_id,)).fetchone() is None:
            raise HTTPException(404, "Event not found.")
        db.execute("INSERT INTO saved_events (user_id, event_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
                   (user["id"], event_id))


@router.delete("/{event_id}/saved", status_code=204)
def remove_saved_event(event_id: int, request: Request, user=Depends(current_user)):
    with connect(request.app.state.database_path, write=True) as db:
        db.execute("DELETE FROM saved_events WHERE user_id = ? AND event_id = ?", (user["id"], event_id))


@router.get("/search", dependencies=[Depends(current_user)])
def search_events(
    request: Request,
    name: Annotated[str, Query(max_length=100)] = "",
    venue: Annotated[str, Query(max_length=100)] = "",
    category: Annotated[str, Query(max_length=100)] = "",
    date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0, le=1_000_000, decimal_places=2)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0, le=1_000_000, decimal_places=2)] = None,
    grouped: bool = False,
):
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(422, "The start of the date range must come before the end.")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(422, "Minimum price cannot exceed maximum price.")
    conditions = []
    values = []
    for condition, value in (
        (" AND lower(name) LIKE lower(?) ESCAPE '!'", contains_pattern(name)),
        (" AND lower(venue) LIKE lower(?) ESCAPE '!'", contains_pattern(venue)),
        (" AND lower(category) = lower(?)", category.strip() or None),
        (" AND starts_at >= ?", utc_text(date_from) if date_from is not None else None),
        (" AND starts_at <= ?", utc_text(date_to) if date_to is not None else None),
        (" AND price_cents >= ?", int(min_price * 100) if min_price is not None else None),
        (" AND price_cents <= ?", int(max_price * 100) if max_price is not None else None),
    ):
        if value is not None:
            conditions.append(condition)
            values.append(value)
    return find_events(request.app.state.database_path, conditions, values, grouped=grouped)


@router.put("/{event_id}")
def update_event(event_id: int, event: EventUpdate, request: Request, user=Depends(event_manager)):
    path = request.app.state.database_path
    try:
        with connect(path, write=True) as db:
            lock_schedule(db, path, event_id, user)
            starts_at = utc_text(event.starts_at)
            if db.execute(
                """SELECT 1 FROM events JOIN event_showtimes ON events.id = showtime_id
                   WHERE event_showtimes.event_id = ? AND starts_at = ? AND deleted_at IS NULL""",
                (event_id, starts_at),
            ).fetchone():
                raise HTTPException(409, "A showing already starts at that time.")
            row = db.execute(
                """UPDATE events SET code = ?, name = ?, venue = ?, category = ?,
                   starts_at = ?, price_cents = ?, seats_available = COALESCE(?, seats_available), banner_image_url = ?
                   WHERE id = ? RETURNING *""",
                (*event_values(event), event_id),
            ).fetchone()
            db.execute(
                """UPDATE events SET name = ?, venue = ?, category = ?, banner_image_url = ? WHERE deleted_at IS NULL
                   AND id IN (SELECT showtime_id FROM event_showtimes WHERE event_id = ?)""",
                (event.name, event.venue, event.category, event.banner_image_url, event_id),
            )
            return event_view(row)
    except Exception as error:
        if not is_unique_violation(error):
            raise
        raise HTTPException(409, "That event code is already in use.") from error


@router.delete("/{event_id}", status_code=204)
def delete_event(event_id: int, request: Request, user=Depends(event_manager)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        lock_schedule(db, path, event_id, user, allow_showtime=True)
        deleted = db.execute(
            "UPDATE events SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
            (now_text(), event_id),
        )
        if deleted.rowcount == 0:
            raise HTTPException(404, "Event not found.")
        db.execute(
            """UPDATE events SET deleted_at = ? WHERE deleted_at IS NULL AND id IN
               (SELECT showtime_id FROM event_showtimes WHERE event_id = ?)""", (now_text(), event_id),
        )
    return Response(status_code=204)


@router.post("/{event_id}/add-seats")
def add_seats(event_id: int, data: AddSeats, request: Request, user=Depends(event_manager)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        lock_schedule(db, path, event_id, user, allow_showtime=True)
        row = db.execute(
            """UPDATE events SET seats_available = seats_available + ?
               WHERE id = ? AND deleted_at IS NULL RETURNING *""",
            (data.seats, event_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Event not found.")
        return event_view(row)
