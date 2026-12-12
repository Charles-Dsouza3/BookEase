from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture
def event_url(client, admin, event_data):
    event = client.post("/api/events", headers=admin, json=event_data).json()
    return f"/api/events/{event['id']}"


def available(client, user):
    return client.get("/api/events", headers=user).json()[0]["seats_available"]


def book(client, event_url, user, tickets):
    return client.post(event_url + "/book", headers=user, json={"tickets": tickets})


def test_booking_saves_total_price_and_inventory(client, event_url, admin, customer, event_data):
    result = client.post(event_url + "/book", headers=customer, json={
        "tickets": 3, "seats": ["A-01", "A-02", "A-03"],
    })
    assert result.status_code == 201
    booking = result.json()
    assert booking["tickets"] == 3
    assert booking["status"] == "confirmed"
    assert booking["total_price"] == 599.85
    assert booking["user_id"] > 0
    assert booking["event_id"] == int(event_url.split("/")[-1])
    assert datetime.fromisoformat(booking["booked_at"]).utcoffset() == timedelta(0)
    assert available(client, customer) == 2
    assert client.get(event_url + "/seats", headers=customer).json()["seats"][0]["available"] is False
    client.put(event_url, headers=admin, json=event_data | {"ticket_price": "150", "seats_available": 2})
    assert client.get("/api/bookings/me", headers=customer).json() == [booking]
    assert client.get("/api/bookings/me", headers=admin).json() == []


@pytest.mark.parametrize(("tickets", "status_code"), [
    (0, 422), (-1, 422), (1.5, 422), (2.0, 422), ("2", 422), (True, 422), (6, 409),
])
def test_invalid_quantity_keeps_inventory_and_bookings_unchanged(
    client, event_url, customer, tickets, status_code,
):
    response = book(client, event_url, customer, tickets)
    assert response.status_code == status_code
    assert response.json()["detail"]
    assert available(client, customer) == 5
    assert client.get("/api/bookings/me", headers=customer).json() == []


def test_only_owner_can_cancel_and_seats_are_returned_once(client, event_url, admin, customer):
    booking_id = client.post(event_url + "/book", headers=customer, json={
        "tickets": 2, "seats": ["A-01", "A-02"],
    }).json()["id"]
    url = f"/api/bookings/{booking_id}/cancel"
    assert client.post(url, headers=admin).status_code == 403
    assert available(client, customer) == 3
    result = client.post(url, headers=customer)
    assert result.status_code == 200
    assert result.json()["status"] == "cancelled"
    assert client.post(url, headers=customer).status_code == 409
    assert available(client, customer) == 5
    assert client.get("/api/bookings/me", headers=customer).json()[0]["status"] == "cancelled"


def test_started_event_cannot_be_booked_or_cancelled(client, event_url, admin, customer, event_data):
    booking = client.post(event_url + "/book", headers=customer, json={
        "tickets": 2, "seats": ["A-01", "A-02"],
    }).json()
    started = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    client.put(event_url, headers=admin, json=event_data | {"starts_at": started, "seats_available": 3})
    assert client.post(event_url + "/book", headers=customer, json={
        "tickets": 1, "seats": ["A-03"],
    }).status_code == 409
    assert client.post(f"/api/bookings/{booking['id']}/cancel", headers=customer).status_code == 409
    assert client.get("/api/bookings/me", headers=customer).json()[0]["status"] == "confirmed"


def test_two_requests_cannot_both_take_the_final_seats(client, event_url, customer):
    choices = [["A-01", "A-02", "A-03", "A-04", "A-05"]] * 2
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(
            lambda seats: client.post(event_url + "/book", headers=customer,
                                      json={"tickets": 5, "seats": seats}), choices,
        ))
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert available(client, customer) == 0
    assert len(client.get("/api/bookings/me", headers=customer).json()) == 1


def test_deleted_event_retains_booking_history(client, event_url, admin, customer):
    booking = client.post(event_url + "/book", headers=customer, json={
        "tickets": 1, "seats": ["A-01"],
    }).json()
    assert client.delete(event_url, headers=admin).status_code == 204
    assert client.post(event_url + "/book", headers=customer, json={
        "tickets": 1, "seats": ["A-02"],
    }).status_code == 404
    result = client.get("/api/bookings/me", headers=customer)
    assert result.json()[0]["event_deleted"] is True
    assert client.post(f"/api/bookings/{booking['id']}/cancel", headers=customer).status_code == 200


def test_booking_endpoints_require_login_and_return_404_for_missing_records(client, customer):
    assert client.get("/api/bookings/me").status_code == 401
    assert client.post("/api/events/99/book", json={"tickets": 1}).status_code == 401
    assert client.post("/api/bookings/99/cancel").status_code == 401
    assert client.post("/api/events/99/book", headers=customer,
                       json={"tickets": 1, "seats": ["A-01"]}).status_code == 404
    assert client.post("/api/bookings/99/cancel", headers=customer).status_code == 404


def test_invalid_seat_increase_leaves_inventory_unchanged(client, event_url, admin):
    result = client.post(event_url + "/add-seats", headers=admin, json={"seats": 0})
    assert result.status_code == 422
    assert available(client, admin) == 5


def test_numbered_seat_conflict_and_release_in_larger_venue(client, admin, customer, event_data):
    event = client.post("/api/events", headers=admin, json=event_data | {"seats_available": 131}).json()
    url = f"/api/events/{event['id']}"
    layout = client.get(url + "/seats?section=4", headers=customer).json()
    assert layout["sections"] == 5
    codes = [seat["code"] for seat in layout["seats"]]
    assert len(set(codes)) == len(codes) == 11
    selection = {"tickets": 1, "seats": codes[:1]}
    first = client.post(url + "/book", headers=customer, json=selection)
    assert first.status_code == 201
    assert first.json()["seats"] == codes[:1]
    reserved = client.get(url + "/seats?section=4", headers=customer).json()["seats"][0]
    assert reserved == {"code": codes[0], "available": False, "reserved": True, "held": False}
    assert client.post(url + "/book", headers=admin, json=selection).status_code == 409
    cancelled = client.post(f"/api/bookings/{first.json()['id']}/cancel", headers=customer)
    assert cancelled.json()["seats"] == codes[:1]
    released = client.get(url + "/seats?section=4", headers=customer).json()["seats"][0]
    assert released == {"code": codes[0], "available": True, "reserved": False, "held": False}
    assert client.post(url + "/book", headers=admin, json=selection).status_code == 201


def test_checkout_holds_block_other_buyers_and_confirmation_is_retry_safe(
    client, event_url, admin, customer, event_data,
):
    first_hold = client.post(event_url + "/holds", headers=customer, json={"seats": ["A-01"]})
    assert first_hold.status_code == 201
    hold = first_hold.json()
    confirm = f"{event_url}/holds/{hold['key']}/confirm"
    seat = client.get(event_url + "/seats", headers=admin).json()["seats"][0]
    assert seat == {"code": "A-01", "available": False, "reserved": False, "held": True}
    assert client.post(event_url + "/holds", headers=admin, json={"seats": ["A-01"]}).status_code == 409
    assert client.post(event_url + "/book", headers=admin,
                       json={"tickets": 1, "seats": ["A-01"]}).status_code == 409
    assert client.post(confirm, headers=admin).status_code == 404
    assert client.put(event_url, headers=admin, json=event_data | {"ticket_price": "150"}).status_code == 200
    first = client.post(confirm, headers=customer)
    assert first.status_code == 200
    assert first.json()["total_price"] == hold["total"] == 199.95
    assert client.post(confirm, headers=customer).json()["id"] == first.json()["id"]
    assert available(client, customer) == 4


def test_expired_or_released_holds_free_seats(client, event_url, admin, customer, monkeypatch):
    from ticket_app import bookings

    hold = client.post(event_url + "/holds", headers=customer, json={"seats": ["A-01"]}).json()
    monkeypatch.setattr(bookings, "now_text", lambda: hold["expires_at"])
    confirm = f"{event_url}/holds/{hold['key']}/confirm"
    assert client.post(confirm, headers=customer).status_code == 409
    second = client.post(event_url + "/holds", headers=admin, json={"seats": ["A-01"]})
    assert second.status_code == 201
    assert client.delete(f"{event_url}/holds/{second.json()['key']}", headers=admin).status_code == 204
    assert client.get(event_url + "/seats", headers=customer).json()["seats"][0]["available"]


def test_saved_events_are_private_and_saving_is_idempotent(client, event_url, admin, customer):
    url = event_url + "/saved"
    assert client.put(url, headers=customer).status_code == 204
    assert client.put(url, headers=customer).status_code == 204
    assert len(client.get("/api/events/saved", headers=customer).json()) == 1
    assert client.get("/api/events/saved", headers=admin).json() == []
    assert client.delete(url, headers=customer).status_code == 204
    assert client.get("/api/events/saved", headers=customer).json() == []


def test_movie_showtimes_have_independent_inventory(client, admin, customer, event_data):
    start = datetime.now(timezone.utc) + timedelta(days=7)
    event = client.post("/api/events", headers=admin, json=event_data | {
        "category": "Movie", "starts_at": start.isoformat(), "seats_available": 84,
    }).json()
    root = f"/api/events/{event['id']}"
    slots = [start + timedelta(hours=3), start + timedelta(days=1)]
    for slot in slots:
        payload = {"starts_at": slot.isoformat(), "ticket_price": "240", "seats_available": 84}
        assert client.post(root + "/showtimes", headers=customer, json=payload).status_code == 403
        assert client.post(root + "/showtimes", headers=admin, json=payload).status_code == 201
        assert client.post(root + "/showtimes", headers=admin, json=payload).status_code == 409
    showtimes = client.get(root + "/showtimes", headers=customer).json()
    assert len(showtimes) == 3
    cards = client.get("/api/events?grouped=true", headers=customer).json()
    assert [(card["id"], card["showtime_count"]) for card in cards] == [(event["id"], 3)]
    first = f"/api/events/{showtimes[1]['id']}"
    second = f"/api/events/{showtimes[2]['id']}"
    holds = [client.post(show + "/holds", headers=customer, json={"seats": ["A-01"]}).json()
             for show in (first, second)]
    for show, hold in zip((first, second), holds):
        booking = client.post(f"{show}/holds/{hold['key']}/confirm", headers=customer).json()
        assert booking["seats"] == ["A-01"]
        assert booking["total_price"] == 240
        assert booking["event_id"] == int(show.rsplit("/", 1)[1])
    movie_map = client.get(first + "/seats", headers=customer).json()
    assert len(movie_map["seats"]) == 84
    assert movie_map["seats"][0]["reserved"]
    assert client.delete(root, headers=admin).status_code == 204
    assert client.get(root + "/showtimes", headers=customer).json() == []
    assert all(record["event_deleted"] for record in client.get("/api/bookings/me", headers=customer).json())
