# Test report

Run on 10 December 2026 on Windows with Python 3.11, Node.js 24 and Microsoft Edge.

## Backend

```text
32 passed in 52.66s
```

| Module | Statements | Missed | Line coverage |
| --- | ---: | ---: | ---: |
| Authentication | 60 | 2 | 97% |
| Bookings | 49 | 0 | 100% |
| SQLite connection and setup | 17 | 0 | 100% |
| Events and search | 88 | 2 | 98% |
| Application factory and validation errors | 24 | 4 | 83% |
| **Total** | **238** | **8** | **97%** |

Coverage measures Python statements in the API and database modules. The separate sample-data and admin-provisioning CLI is excluded. The browser check started the API through its environment-based application factory and used the sample-data command.

| Behavior | Evidence |
| --- | --- |
| Authentication and roles | Registration, duplicate email, bad password and role injection tests. Token and role checks on protected endpoints. |
| Events | Create, edit, delete, increase seats, reject duplicate codes on create and edit, exclude past events from discovery and reopen the SQLite file. |
| Search | Name, venue, category, date and price filters, inclusive bounds, combined filters and reversed-range errors. |
| Booking | Correct quantity, stored total, reduced inventory, protected access, customer-only history and unchanged inventory on invalid requests. |
| Cancellation | Owner-only action before start time, single cancellation and seat restoration. Booking history survives event deletion. |
| Concurrency | Two requests compete for the final five seats. One returns 201 and the other returns 409, with one booking stored. |

## Frontend and browser

The frontend installed from its lockfile using `npm ci` and compiled with `npm run build`. A Playwright smoke check opened the Vite preview in Microsoft Edge and sent requests to the running FastAPI backend with an isolated SQLite file.

| Flow | Result |
| --- | --- |
| Customer registers, browses, filters, books two tickets and sees the saved total | Pass |
| Customer cancels and sees seats return and the cancellation button disappear | Pass |
| Sold-out event has booking disabled and the customer has no Admin tab | Pass |
| Admin signs in, creates an event, adds seats, edits details and deletes it | Pass |
| Editing the event keeps the added seats | Pass |
| Mobile search filters open and apply at a 390 px viewport with no horizontal overflow | Pass |
| Unhandled page exceptions during the smoke check | 0 |

## Hosted database compatibility

On 12 December 2026, the same 32 API tests passed with SQLite and with an isolated PostgreSQL 18 server. The PostgreSQL run included the last-seat concurrency test, cancellation and price history. The line coverage above describes the initial SQLite implementation.

An Edge smoke check on the live Render service registered a temporary customer, booked two tickets, reloaded the app, confirmed the saved booking, cancelled it, and verified that the original seat count returned.

## Seat picker

The seat picker suite passed on SQLite and PostgreSQL with 33 API tests per database. Coverage includes selecting seats in a 131-seat venue, rejecting a conflicting seat selection while other seats are still open, releasing a seat on cancellation, and retaining its label in booking history.

The React production build succeeded. An Edge check confirmed adjacent-seat selection, the price total, numbered seats in My Bookings, cancellation, admin event management and the seat picker at a 390 px viewport.

## Timed checkout and saved events

The API suite now checks that another account cannot take held seats or confirm somebody else’s hold. It also checks that the held price survives an event price update, a repeated confirmation returns the original booking, and expired or released holds free the seats. Saving an event twice is safe, and saved events are scoped to the account.

Edge verified saving an event and opening the shortlist, filtering by category, reviewing a timed hold, confirming, downloading a calendar entry, and cancelling the reservation.

## Showtimes and movie seating

All 37 API tests passed on SQLite and PostgreSQL. The showtime test checks admin permissions, rejection of duplicate start times, grouping showings under one event, and separate seat inventory for different showings.

The production build passed. Edge verified date and time selection, the cinema map and its mobile layout, the existing non-movie picker, and adding and editing an additional showing as an admin.
