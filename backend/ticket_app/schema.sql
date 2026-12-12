CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin'))
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    venue TEXT NOT NULL,
    category TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    seats_available INTEGER NOT NULL CHECK (seats_available >= 0),
    banner_image_url TEXT,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS organizers (
    account_id INTEGER NOT NULL PRIMARY KEY REFERENCES users(id),
    organization_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_owners (
    event_id INTEGER NOT NULL PRIMARY KEY REFERENCES events(id),
    account_id INTEGER NOT NULL REFERENCES organizers(account_id)
);
CREATE INDEX IF NOT EXISTS event_owners_account ON event_owners(account_id);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    event_id INTEGER NOT NULL REFERENCES events(id),
    tickets INTEGER NOT NULL CHECK (tickets > 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    booked_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed'
        CHECK (status IN ('confirmed', 'cancelled'))
);

CREATE TABLE IF NOT EXISTS event_showtimes (
    showtime_id INTEGER NOT NULL PRIMARY KEY REFERENCES events(id),
    event_id INTEGER NOT NULL REFERENCES events(id)
);
CREATE INDEX IF NOT EXISTS showtimes_event ON event_showtimes(event_id);

CREATE TABLE IF NOT EXISTS seat_assignments (
    event_id INTEGER NOT NULL REFERENCES events(id),
    seat_code TEXT NOT NULL,
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    released INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (booking_id, seat_code)
);

CREATE UNIQUE INDEX IF NOT EXISTS active_event_seat ON seat_assignments(event_id, seat_code) WHERE released = 0;
CREATE TABLE IF NOT EXISTS seat_holds (
    hold_key TEXT PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    booking_id INTEGER REFERENCES bookings(id)
);
CREATE TABLE IF NOT EXISTS hold_seats (
    hold_key TEXT NOT NULL REFERENCES seat_holds(hold_key) ON DELETE CASCADE,
    seat_code TEXT NOT NULL,
    PRIMARY KEY (hold_key, seat_code)
);
CREATE INDEX IF NOT EXISTS holds_event_expiry ON seat_holds(event_id, expires_at);
CREATE TABLE IF NOT EXISTS saved_events (
    user_id INTEGER NOT NULL REFERENCES users(id),
    event_id INTEGER NOT NULL REFERENCES events(id),
    PRIMARY KEY (user_id, event_id)
);
CREATE INDEX IF NOT EXISTS events_start ON events(starts_at);
CREATE INDEX IF NOT EXISTS bookings_user ON bookings(user_id);
