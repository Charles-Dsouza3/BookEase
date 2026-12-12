# House Lights

House Lights is a ticket booking app for the Incubyte TDD kata. Customers can sign up, find upcoming events, book tickets and cancel their own bookings before an event starts. Admins can add, edit and remove events, set their banner image, and increase seat availability.

The frontend uses HTML, CSS, React and Tailwind. Vite sends requests under `/api` to the FastAPI backend during local development and preview. SQLite stores user accounts, events and bookings in a file for local setup. The hosted configuration uses PostgreSQL.

*Live demo:* <https://house-lights-charles.onrender.com/>

## Run locally

You need Python 3.11 or later with SQLite 3.35 or later, Node.js 22 or later, and Git if you are cloning the repository. Run the following commands from the repository root in PowerShell.

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:TICKET_SECRET = (python -c "import secrets; print(secrets.token_hex(32))")
.\.venv\Scripts\python.exe -m ticket_app.setup_data seed-events
.\.venv\Scripts\python.exe -m ticket_app.setup_data create-admin admin@example.com
.\.venv\Scripts\python.exe -m uvicorn ticket_app.main:create_default_app --factory --reload --port 8000
```

The `seed-events` command is optional. It inserts sample events with future dates and skips event codes that already exist. The optional `create-admin` command prompts for a password. Run it once per admin email. Public registration creates customer accounts. Set `TICKET_DB` before running these commands if you want to use a file other than `backend/booking.sqlite3`. Generating a new signing secret invalidates existing login tokens.

On macOS or Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python` and set the secret with `export TICKET_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"`.

The API documentation is at [localhost:8000/docs](http://127.0.0.1:8000/docs).

### Frontend

Open a second terminal at the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

In PowerShell, use `npm.cmd` if the PowerShell execution policy blocks `npm.ps1`. For a compiled build, run `npm run build` then `npm run preview` with the backend running. Stop the development server before starting preview because both use port 5173.

Open [House Lights](http://127.0.0.1:5173). Create a customer account to try booking. Sign in with the account created by `create-admin` to see the Admin page.

## Deployment

Open the [live House Lights demo](https://house-lights-charles.onrender.com). The free Render instance may take a moment to wake up after inactivity.

The root Dockerfile builds the React frontend and serves it from FastAPI alongside `/api`. Render supplies the web server port. Configure `DATABASE_URL` with the hosted PostgreSQL connection string and set `TICKET_SECRET` to a random value of at least 32 bytes in the deployment environment. Set `TICKET_SEED_EVENTS=1` to load the demo catalogue. The seed command keeps existing rows and skips event codes that already exist. Use a separate PostgreSQL database for tests.

To create a hosted platform admin, run the same `create-admin` command from the backend folder with `DATABASE_URL` set to the hosted project’s connection string in your local shell. Keep that connection string in private environment settings.

### Host events as an organization

On the sign-in screen, choose **Host events with your organization**, enter your organization name, email and password, then open **Organizer** in the navigation. Each organizer account can create events and manage the details, banners, seats and showtimes for events it created. Upcoming events appear in the shared catalog. Platform admins can manage all events, including events created before organizer signup was added.

### Reset an admin password

Run this from `backend`, replacing the example email with the one you used to create your admin account.

```powershell
.\.venv\Scripts\python.exe -m ticket_app.setup_data reset-admin-password admin@example.com
```

Enter the new password twice at the hidden prompts. For the local app, use the same SQLite file as the running backend. For the hosted app, set `DATABASE_URL` in that shell to the House Lights PostgreSQL connection string first. Sign out and sign in with the new password after the reset.

## Views

### Event discovery

![Upcoming events with search filters, remaining seats and ticket controls](docs/screenshots/events.png)

### Seat selection

Choose an event, date, and time before selecting seats. Each showing has its own inventory, price, and checkout holds. Movies use a cinema map with lettered rows, numbered seats, aisles, and a screen marker. Other events use the venue section picker. My Bookings records the selected start time and seat labels.

![Venue seat picker with two selected seats and a price summary](docs/screenshots/seat-picker.png)

See the [mobile seat picker](docs/screenshots/seats-mobile.png).

![Date and time selection on mobile](docs/screenshots/showtimes.png)

![Movie auditorium with numbered rows and a screen marker](docs/screenshots/cinema-seats.png)

Admins can add a showing from an event’s **Add showtime** button. Set its start time, ticket price and starting capacity. Use **Edit showtime** to adjust that showing. Edit an event to paste a public image URL in **Banner image URL** and preview it before saving; leave the field empty to return to the built in artwork. Its banner is shared by all its showings. Removing an event removes all its showings from discovery. Existing bookings remain visible in booking history.

### Checkout and saved events

Reviewing a booking holds the selected seats and price for up to five minutes. The timer reflects the server’s deadline. A hold frees its seats when it expires or is released, and retrying confirmation returns the same booking. The demo confirms reservations without collecting payments.

![Checkout review showing held seats and a countdown](docs/screenshots/checkout.png)

Save events to your account and find them again from the **Saved** tab. Browse by category or sort by date, price or availability. Upcoming confirmed bookings include a reference and a calendar download.

### How checkout protects seats

```mermaid
sequenceDiagram
    actor Customer
    participant App as React
    participant API as FastAPI
    participant DB as SQLite or PostgreSQL
    Customer->>App: Review selected seats
    App->>API: Create hold
    API->>DB: Lock event and check active reservations
    DB-->>API: Save hold with a price and deadline
    API-->>App: Return hold and countdown
    Customer->>App: Confirm booking
    App->>API: Confirm hold
    API->>DB: Save booking and seats in one transaction
    API-->>App: Return booking reference
```

### My bookings

![A confirmed booking with its ticket count, total and cancellation button](docs/screenshots/my-bookings.png)

### Admin

![Event creation form and event management controls](docs/screenshots/admin.png)

The [mobile screenshot](docs/screenshots/mobile.png) shows the event list and collapsible search filters.

## API

Use the access token returned by login as a bearer token for protected requests. Dates sent to the API include a timezone, for example `2027-01-15T18:00:00+05:30`. The API stores times in UTC and the browser displays them in the viewer’s timezone. Ticket prices are in INR.

| Method and path | Access | Behavior |
| --- | --- | --- |
| `POST /api/auth/register` | Public | Accepts `email` and `password`. Creates a customer. |
| `POST /api/auth/login` | Public | Accepts `email` and `password`. Returns a signed token and account role. |
| `POST /api/auth/register-organizer` | Public | Creates an organizer account with `organization_name`, `email` and `password`. |
| `GET /api/events` | Signed in | Lists upcoming events. With `include_past=true`, organizers see their own events and platform admins see all events. |
| `GET /api/events/search` | Signed in | Filters upcoming events by `name`, `venue`, `category`, `date_from`, `date_to`, `min_price` and `max_price`. Search terms combine and the range endpoints are inclusive. |
| `POST /api/events` | Admin or organizer | Creates an event with `code`, `name`, `venue`, `category`, `starts_at`, `ticket_price`, `seats_available` and optional `banner_image_url`. |
| `PUT /api/events/{id}` | Admin or event owner | Updates an event. Omit `seats_available` to keep its current value. Set `banner_image_url` to an http(s) image URL or `null` to use the default artwork. |
| `DELETE /api/events/{id}` | Admin or event owner | Removes an event from discovery and preserves existing bookings. |
| `POST /api/events/{id}/add-seats` | Admin or event owner | Adds a positive whole number of seats, for example `{"seats": 50}`. |
| `GET /api/events/{id}/seats?section=0` | Signed in | Lists numbered seats and their availability for a section. |
| `GET /api/events/{id}/showtimes` | Signed in | Lists upcoming showtimes and their prices and seat counts. |
| `POST /api/events/{id}/showtimes` | Admin or event owner | Adds a showing with its own start time, price and capacity. |
| `PUT /api/events/{id}/showtimes/{showtime_id}` | Admin or event owner | Updates an additional showing. |
| `POST /api/events/{id}/holds` | Signed in | Holds up to eight selected seats and their price until the deadline. |
| `POST /api/events/{id}/holds/{key}/confirm` | Hold owner | Confirms the hold. Repeated requests return the same booking. |
| `DELETE /api/events/{id}/holds/{key}` | Hold owner | Releases an unconfirmed hold. |
| `GET /api/events/saved` | Signed in | Lists the account’s saved upcoming events. |
| `PUT /api/events/{id}/saved`, `DELETE /api/events/{id}/saved` | Signed in | Saves or removes an event for the account. |
| `POST /api/events/{id}/book` | Signed in | Accepts a ticket count with up to eight distinct seat codes, for example `{"tickets": 2, "seats": ["A-01", "A-02"]}`. A quantity-only request assigns available seats automatically. |
| `GET /api/bookings/me` | Signed in | Returns the caller’s confirmed and cancelled bookings. |
| `POST /api/bookings/{id}/cancel` | Booking owner | Cancels one confirmed booking before the event starts and returns its seats. |

## How the booking rules work

- The database has a unique constraint on event codes. The API trims and uppercases codes before saving them, and returns HTTP 409 for duplicates.
- A booking opens a write transaction before checking the remaining seats. SQLite serializes writers, while PostgreSQL locks the event row. The transaction saves the new booking and the reduced seat count together.
- Ticket prices are stored as integer minor units. A ₹199.95 ticket becomes 19,995 paise. A three-ticket booking stores 59,985 paise as its total, so later price changes cannot alter it.
- Cancellation checks the owner's ID, booking status and event start time inside its transaction. It records the cancellation and restores availability together.
- An event removed by an admin stays in SQLite with a deletion timestamp. Its bookings can still be viewed and cancelled under the normal rules. The event code stays reserved.

## Tests

From `backend`, with the development dependencies installed, run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m coverage run --source=ticket_app -m pytest -q
.\.venv\Scripts\python.exe -m coverage report --omit="*/setup_data.py" -m
```

The tests make HTTP requests through FastAPI’s [TestClient](https://fastapi.tiangolo.com/tutorial/testing/) and use a fresh SQLite file for each test by default. Set `TEST_POSTGRES_URL` to a dedicated development PostgreSQL database to run the same tests in isolated temporary schemas. See the [test report](docs/test-report.md) for the results and browser checks. Git history records test-first changes for authentication, events, booking and cancellation, plus the extraction of the SQLite schema after the tests passed.

## My AI Usage

I used OpenAI Codex to implement and test the app, including the seat picker, showtimes and timed checkout. The concurrency tests verify that competing requests cannot reserve the same seat for a showing. Git co-author trailers credit AI-assisted commits. See [`prompts/`](prompts/) for chat history submission instructions.
