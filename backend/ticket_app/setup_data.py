"""Local commands to manage admin passwords and load sample events."""

import argparse
from datetime import datetime, timedelta, timezone
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError

from .auth import Registration, create_user, salted_password_hash
from .db import connect, database_setting, init_db
from .events import EventInput, event_values, insert_showtime, utc_text


def seed_events(path):
    today = datetime.now(timezone.utc)
    samples = [
        ("JAZZ-01", "Jazz Under the Stars", "City Hall, Pune", "Concert", 3, 650, 24),
        ("WEB-02", "Build for the Web", "Studio 42, Pune", "Conference", 7, 499, 35),
        ("PLAY-03", "The Last Local", "The Little Theatre, Mumbai", "Theatre", 12, 350, 0),
        ("RUN-04", "Sunrise 5K", "Riverfront, Ahmedabad", "Sports", 18, 250, 70),
    ]
    with connect(path, write=True) as db:
        for code, name, venue, category, days, price, seats in samples:
            event = EventInput(
                code=code, name=name, venue=venue, category=category,
                starts_at=today + timedelta(days=days), ticket_price=price, seats_available=seats,
            )
            db.execute(
                """INSERT INTO events (code, name, venue, category, starts_at, price_cents, seats_available, banner_image_url)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(code) DO NOTHING""",
                event_values(event),
            )
        opening = (today + timedelta(days=8)).replace(hour=9, minute=30, second=0, microsecond=0)
        movie = db.execute(
            """INSERT INTO events (code, name, venue, category, starts_at, price_cents, seats_available)
               VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(code) DO NOTHING RETURNING *""",
            ("FILM-01", "The Midnight Signal", "Aurora Cinema, Pune", "Movie", utc_text(opening), 32000, 84),
        ).fetchone()
        if movie:
            for offset in (timedelta(hours=4), timedelta(days=1), timedelta(days=1, hours=4)):
                insert_showtime(db, movie, utc_text(opening + offset), 32000, 84)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin")
    admin.add_argument("email")
    reset = commands.add_parser("reset-admin-password")
    reset.add_argument("email")
    commands.add_parser("seed-events")
    args = parser.parse_args()
    path = database_setting()
    init_db(path)

    if args.command == "seed-events":
        seed_events(path)
        print("Sample events loaded.")
        return

    password = getpass("Admin password (at least 8 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    try:
        data = Registration(email=args.email, password=password)
        if args.command == "reset-admin-password":
            password_hash = salted_password_hash(data.password)
            with connect(path, write=True) as db:
                result = db.execute(
                    "UPDATE users SET password_hash = ? WHERE email = ? AND role = 'admin'",
                    (password_hash, data.email.lower()),
                )
                if result.rowcount != 1:
                    parser.error("No admin account with that email was found in the selected database.")
            print(f"Admin password reset for {data.email}.")
            return
        create_user(path, data.email, data.password, "admin")
    except ValidationError:
        parser.error("Enter a valid email and a password between 8 and 128 characters.")
    except HTTPException as error:
        parser.error(error.detail)
    print(f"Admin created for {data.email}.")


if __name__ == "__main__":
    main()
