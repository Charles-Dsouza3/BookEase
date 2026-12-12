from datetime import datetime, timedelta
from itertools import islice
from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints

from .auth import current_user
from .db import connect, is_postgres
from .events import now_text, utc_text


router = APIRouter(prefix="/api", tags=["Bookings"])
BOOKING_DETAILS = """
    SELECT bookings.*, events.name AS event_name, events.venue AS event_venue,
           events.starts_at AS event_starts_at, events.deleted_at IS NOT NULL AS event_deleted
    FROM bookings JOIN events ON events.id = bookings.event_id
"""


SeatCode = Annotated[str, StringConstraints(pattern=r"^(?:[A-Z]|R[0-9]{1,6})-\d{2}$")]


class BookingInput(BaseModel):
    tickets: int = Field(strict=True, ge=1)
    seats: list[SeatCode] | None = Field(default=None, min_length=1, max_length=8)


class HoldInput(BaseModel):
    seats: list[SeatCode] = Field(min_length=1, max_length=8)


SECTION_SIZE = 30


def seat_code(index):
    row, column = divmod(index, 10)
    label = chr(65 + row) if row < 26 else f"R{row + 1}"
    return f"{label}-{column + 1:02d}"


def seat_index(code):
    row, column = code.split("-")
    row_index = ord(row) - 65 if len(row) == 1 else int(row[1:]) - 1
    return row_index * 10 + int(column) - 1


def active_seats(db, event_id):
    return {row["seat_code"] for row in db.execute(
        "SELECT seat_code FROM seat_assignments WHERE event_id = ? AND released = 0", (event_id,),
    )}


def held_seats(db, event_id, timestamp, exclude=None):
    return {row["seat_code"] for row in db.execute(
        """SELECT hold_seats.seat_code FROM hold_seats JOIN seat_holds USING (hold_key)
           WHERE event_id = ? AND expires_at > ? AND booking_id IS NULL AND hold_key <> ?""",
        (event_id, timestamp, exclude or ""),
    )}


def inventory(event, booked):
    capacity = event["seats_available"] + len(booked)
    visible = max(capacity, max((seat_index(code) + 1 for code in booked), default=0))
    # If an admin reduces inventory, keep existing seat labels visible and close surplus places.
    open_codes = (seat_code(index) for index in range(visible))
    return visible, islice((code for code in open_codes if code not in booked), event["seats_available"])


@router.get("/events/{event_id}/seats")
def get_seats(event_id: int, request: Request, section: int = Query(0, ge=0), user=Depends(current_user)):
    path = request.app.state.database_path
    lock = " FOR SHARE" if is_postgres(path) else ""
    with connect(path) as db:
        if not lock:
            db.execute("BEGIN")
        event = db.execute(
            "SELECT * FROM events WHERE id = ? AND deleted_at IS NULL" + lock, (event_id,),
        ).fetchone()
        if event is None:
            raise HTTPException(404, "Event not found.")
        booked = active_seats(db, event_id)
        held = held_seats(db, event_id, now_text())
        visible, open_codes = inventory(event, booked)
        section_size = 90 if event["category"].strip().lower() in {"movie", "movies", "cinema", "film"} else SECTION_SIZE
        start = section * section_size
        end = min(start + section_size, visible)
        codes = [seat_code(index) for index in range(start, end)]
        if visible == event["seats_available"] + len(booked):
            available = set(codes) - booked
        else:
            available = {code for code in open_codes if seat_index(code) >= start and seat_index(code) < end}
        return {
            "sections": (visible + section_size - 1) // section_size,
            "price": event["price_cents"] / 100,
            "seats": [{"code": code, "available": code in available and code not in held,
                       "reserved": code in booked, "held": code in held} for code in codes],
        }


def booking_view(db, row):
    booking = dict(row)
    booking["total_price"] = booking.pop("total_cents") / 100
    booking["event_deleted"] = bool(booking["event_deleted"])
    booking["seats"] = [seat["seat_code"] for seat in db.execute(
        "SELECT seat_code FROM seat_assignments WHERE booking_id = ? ORDER BY seat_code", (booking["id"],),
    )]
    return booking


def booking_by_id(db, booking_id, *, lock=False):
    statement = BOOKING_DETAILS + " WHERE bookings.id = ?"
    if lock:
        statement += " FOR UPDATE OF bookings, events"
    return db.execute(statement, (booking_id,)).fetchone()


def lock_event(db, path, event_id):
    statement = "SELECT * FROM events WHERE id = ? AND deleted_at IS NULL"
    if is_postgres(path):
        statement += " FOR UPDATE"
    event = db.execute(statement, (event_id,)).fetchone()
    if event is None:
        raise HTTPException(404, "Event not found.")
    return event


def choose_seats(event, booked, held, count, requested=None):
    if count > event["seats_available"]:
        raise HTTPException(409, f"Only {event['seats_available']} seats are available.")
    visible, open_codes = inventory(event, booked)
    if requested is None:
        selected = list(islice((code for code in open_codes if code not in held), count))
        if len(selected) == count:
            return selected
    else:
        selected = set(requested)
        if len(requested) != count or len(selected) != count:
            raise HTTPException(422, "Choose a different seat for every ticket.")
        if visible == event["seats_available"] + len(booked):
            valid = all(0 <= seat_index(code) < visible and seat_code(seat_index(code)) == code
                        and code not in booked for code in selected)
        else:
            valid = selected.issubset(open_codes)
        if valid and selected.isdisjoint(held):
            return sorted(selected, key=seat_index)
    raise HTTPException(409, "Some selected seats are no longer available. Please pick again.")


def save_booking(db, event_id, user_id, seats, price, timestamp):
    db.execute("UPDATE events SET seats_available = seats_available - ? WHERE id = ?", (len(seats), event_id))
    booking_id = db.execute(
        """INSERT INTO bookings (user_id, event_id, tickets, total_cents, booked_at)
           VALUES (?, ?, ?, ?, ?) RETURNING id""",
        (user_id, event_id, len(seats), len(seats) * price, timestamp),
    ).fetchone()["id"]
    for seat in seats:
        db.execute("INSERT INTO seat_assignments (event_id, seat_code, booking_id) VALUES (?, ?, ?)",
                   (event_id, seat, booking_id))
    return booking_view(db, booking_by_id(db, booking_id))


@router.post("/events/{event_id}/book", status_code=201)
def book(event_id: int, data: BookingInput, request: Request, user=Depends(current_user)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        event = lock_event(db, path, event_id)
        timestamp = now_text()
        if event["starts_at"] <= timestamp:
            raise HTTPException(409, "This event has already started.")
        seats = choose_seats(event, active_seats(db, event_id), held_seats(db, event_id, timestamp),
                             data.tickets, data.seats)
        return save_booking(db, event_id, user["id"], seats, event["price_cents"], timestamp)


@router.post("/events/{event_id}/holds", status_code=201)
def create_hold(event_id: int, data: HoldInput, request: Request, user=Depends(current_user)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        event = lock_event(db, path, event_id)
        timestamp = now_text()
        if event["starts_at"] <= timestamp:
            raise HTTPException(409, "This event has already started.")
        db.execute("""DELETE FROM seat_holds WHERE event_id = ? AND booking_id IS NULL
                      AND (expires_at <= ? OR user_id = ?)""", (event_id, timestamp, user["id"]))
        seats = choose_seats(event, active_seats(db, event_id), held_seats(db, event_id, timestamp),
                             len(data.seats), data.seats)
        key = token_urlsafe(18)
        expires_at = min(event["starts_at"], utc_text(datetime.fromisoformat(timestamp) + timedelta(minutes=5)))
        db.execute("""INSERT INTO seat_holds (hold_key, event_id, user_id, expires_at, price_cents)
                      VALUES (?, ?, ?, ?, ?)""", (key, event_id, user["id"], expires_at, event["price_cents"]))
        for seat in seats:
            db.execute("INSERT INTO hold_seats (hold_key, seat_code) VALUES (?, ?)", (key, seat))
        return {"key": key, "seats": seats, "expires_at": expires_at, "server_time": timestamp,
                "total": len(seats) * event["price_cents"] / 100}


@router.post("/events/{event_id}/holds/{key}/confirm")
def confirm_hold(event_id: int, key: str, request: Request, user=Depends(current_user)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        event = lock_event(db, path, event_id)
        hold = db.execute("SELECT * FROM seat_holds WHERE hold_key = ? AND event_id = ? AND user_id = ?",
                          (key, event_id, user["id"])).fetchone()
        if hold is None:
            raise HTTPException(404, "Seat hold not found.")
        if hold["booking_id"]:
            return booking_view(db, booking_by_id(db, hold["booking_id"]))
        timestamp = now_text()
        if min(hold["expires_at"], event["starts_at"]) <= timestamp:
            raise HTTPException(409, "Your hold expired. Please select your seats again.")
        seats = [row["seat_code"] for row in db.execute(
            "SELECT seat_code FROM hold_seats WHERE hold_key = ?", (key,),
        )]
        seats = choose_seats(event, active_seats(db, event_id), held_seats(db, event_id, timestamp, key),
                             len(seats), seats)
        booking = save_booking(db, event_id, user["id"], seats, hold["price_cents"], timestamp)
        db.execute("UPDATE seat_holds SET booking_id = ? WHERE hold_key = ?", (booking["id"], key))
        return booking


@router.delete("/events/{event_id}/holds/{key}", status_code=204)
def release_hold(event_id: int, key: str, request: Request, user=Depends(current_user)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        lock_event(db, path, event_id)
        db.execute("DELETE FROM seat_holds WHERE hold_key = ? AND event_id = ? AND user_id = ? AND booking_id IS NULL",
                   (key, event_id, user["id"]))


@router.get("/bookings/me")
def my_bookings(request: Request, user=Depends(current_user)):
    with connect(request.app.state.database_path) as db:
        return [booking_view(db, row) for row in db.execute(
            BOOKING_DETAILS + " WHERE user_id = ? ORDER BY booked_at DESC, bookings.id DESC",
            (user["id"],),
        )]


@router.post("/bookings/{booking_id}/cancel")
def cancel(booking_id: int, request: Request, user=Depends(current_user)):
    path = request.app.state.database_path
    with connect(path, write=True) as db:
        booking = booking_by_id(db, booking_id, lock=is_postgres(path))
        if booking is None:
            raise HTTPException(404, "Booking not found.")
        if booking["user_id"] != user["id"]:
            raise HTTPException(403, "Only the person who made this booking can cancel it.")
        if booking["status"] == "cancelled":
            raise HTTPException(409, "This booking has already been cancelled.")
        if booking["event_starts_at"] <= now_text():
            raise HTTPException(409, "This event has already started.")

        db.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
        db.execute("UPDATE seat_assignments SET released = 1 WHERE booking_id = ?", (booking_id,))
        db.execute(
            "UPDATE events SET seats_available = seats_available + ? WHERE id = ?",
            (booking["tickets"], booking["event_id"]),
        )
        return booking_view(db, booking_by_id(db, booking_id))
