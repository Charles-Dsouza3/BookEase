from datetime import datetime, timedelta, timezone

import pytest

from ticket_app.main import create_app
from conftest import TEST_SECRET
from fastapi.testclient import TestClient


def test_event_reads_require_a_valid_token(client):
    assert client.get("/api/events").status_code == 401
    fake = {"Authorization": "Bearer invalid"}
    assert client.get("/api/events/search", headers=fake).status_code == 401


def test_customer_cannot_manage_events(client, customer, event_data):
    assert client.post("/api/events", headers=customer, json=event_data).status_code == 403
    assert client.put("/api/events/1", headers=customer, json=event_data).status_code == 403
    assert client.delete("/api/events/1", headers=customer).status_code == 403
    assert client.post("/api/events/1/add-seats", headers=customer, json={"seats": 4}).status_code == 403


def test_admin_can_create_update_add_seats_and_delete(client, admin, customer, event_data):
    created = client.post("/api/events", headers=admin, json=event_data)
    assert created.status_code == 201
    url = f"/api/events/{created.json()['id']}"
    assert client.put(url, headers=admin, json=event_data | {"venue": "Garden"}).status_code == 200
    increased = client.post(url + "/add-seats", headers=admin, json={"seats": 7})
    assert increased.status_code == 200
    assert increased.json()["seats_available"] == 12
    listing = client.get("/api/events", headers=customer).json()
    assert listing[0]["venue"] == "Garden"
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get("/api/events", headers=customer).json() == []
    assert client.delete(url, headers=admin).status_code == 404


def test_duplicate_code_rejected_on_create_and_update(client, admin, event_data):
    client.post("/api/events", headers=admin, json=event_data)
    duplicate = client.post("/api/events", headers=admin, json=event_data | {"code": "jazz-01"})
    assert duplicate.status_code == 409
    assert "code" in duplicate.json()["detail"].lower()
    other = client.post("/api/events", headers=admin, json=event_data | {"code": "JAZZ-02"}).json()
    assert client.put(f"/api/events/{other['id']}", headers=admin, json=event_data).status_code == 409
    assert client.get("/api/events", headers=admin).json()[1]["code"] == "JAZZ-02"


def test_search_combines_filters_and_omits_past_events(client, admin, event_data):
    client.post("/api/events", headers=admin, json=event_data)
    client.post("/api/events", headers=admin, json=event_data | {
        "code": "TALK-01", "name": "Tech Talks", "category": "Conference", "ticket_price": 300,
    })
    client.post("/api/events", headers=admin, json=event_data | {
        "code": "PAST-01", "starts_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
    })
    filters = {
        "name": "jazz", "venue": "hall", "category": "concert",
        "date_from": event_data["starts_at"], "date_to": event_data["starts_at"],
        "min_price": "199.95", "max_price": "199.95",
    }
    for key, value in filters.items():
        result = client.get("/api/events/search", headers=admin, params={key: value})
        expected = ["JAZZ-01", "TALK-01"] if key in {"venue", "date_from", "date_to", "min_price"} else ["JAZZ-01"]
        assert [event["code"] for event in result.json()] == expected
    results = client.get("/api/events/search", headers=admin, params=filters)
    assert [event["code"] for event in results.json()] == ["JAZZ-01"]
    assert len(client.get("/api/events", headers=admin).json()) == 2
    assert client.get("/api/events/search", headers=admin, params={"min_price": 50, "max_price": 1}).status_code == 422
    assert client.get("/api/events/search", headers=admin, params={"date_from": "2029-01-01T00:00:00Z", "date_to": "2028-01-01T00:00:00Z"}).status_code == 422


@pytest.mark.parametrize("change", [
    {"ticket_price": "1.001"}, {"seats_available": -1}, {"starts_at": "2029-01-01T20:00:00"},
    {"name": "  "},
])
def test_invalid_event_is_rejected(client, admin, event_data, change):
    assert client.post("/api/events", headers=admin, json=event_data | change).status_code == 422


def test_event_and_account_persist_after_reopening(client, admin, db_path, event_data):
    assert client.post("/api/events", headers=admin, json=event_data).status_code == 201
    with TestClient(create_app(db_path, TEST_SECRET)) as reopened:
        response = reopened.get("/api/events", headers=admin)
    assert response.status_code == 200
    assert response.json()[0]["code"] == event_data["code"]


def test_editing_details_can_preserve_current_seat_count(client, admin, event_data):
    event = client.post("/api/events", headers=admin, json=event_data).json()
    url = f"/api/events/{event['id']}"
    client.post(url + "/add-seats", headers=admin, json={"seats": 4})
    changes = {key: value for key, value in event_data.items() if key != "seats_available"}
    edited = client.put(url, headers=admin, json=changes | {"name": "New event name"})
    assert edited.status_code == 200
    assert edited.json()["seats_available"] == 9


def test_only_admin_can_include_past_events_in_management_list(client, admin, customer, event_data):
    started = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    past_event = event_data | {"starts_at": started}
    client.post("/api/events", headers=admin, json=past_event)
    assert client.get("/api/events", headers=admin).json() == []
    assert client.get("/api/events?include_past=true", headers=customer).status_code == 403
    result = client.get("/api/events?include_past=true", headers=admin)
    assert result.status_code == 200
    assert result.json()[0]["code"] == past_event["code"]


def test_organizers_can_only_manage_their_events(client, admin, sign_in, event_data):
    def organizer(name):
        email = f"{name}@example.com"
        registration = client.post("/api/auth/register-organizer", json={
            "email": email, "password": "a-long-test-password", "organization_name": name,
        })
        assert registration.status_code == 201
        assert registration.json()["role"] == "organizer"
        return sign_in(email)

    host = organizer("host")
    other = organizer("other")
    platform_event = client.post("/api/events", headers=admin, json=event_data).json()
    edit = event_data | {"code": "OWN-01", "banner_image_url": "https://example.com/banner.png"}
    created = client.post("/api/events", headers=host, json=edit)
    assert created.status_code == 201
    event_id = created.json()["id"]
    url = f"/api/events/{event_id}"
    showing_data = {
        "starts_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
        "ticket_price": 100, "seats_available": 8,
    }
    showing = client.post(url + "/showtimes", headers=host, json=showing_data)
    assert showing.status_code == 201
    showing_id = showing.json()["id"]
    owned = client.get("/api/events?include_past=true", headers=host).json()
    assert {row["id"] for row in owned} == {event_id, showing_id}
    assert client.get("/api/events?include_past=true", headers=other).json() == []
    assert len(client.get("/api/events?grouped=true", headers=other).json()) == 2
    assert client.put(f"/api/events/{platform_event['id']}", headers=host, json=event_data).status_code == 403

    assert client.put(url, headers=other, json=edit).status_code == 403
    assert client.put(url, headers=host, json=edit).status_code == 200
    assert client.post(url + "/showtimes", headers=other, json=showing_data).status_code == 403
    showtime_url = f"{url}/showtimes/{showing_id}"
    assert client.put(showtime_url, headers=other, json=showing_data).status_code == 403
    assert client.put(showtime_url, headers=host, json=showing_data).status_code == 200
    seats_url = f"/api/events/{showing_id}/add-seats"
    assert client.post(seats_url, headers=other, json={"seats": 1}).status_code == 403
    assert client.post(seats_url, headers=host, json={"seats": 1}).status_code == 200
    assert client.delete(f"/api/events/{showing_id}", headers=other).status_code == 403
    assert client.delete(url, headers=other).status_code == 403
    assert client.put(url, headers=admin, json=edit).status_code == 200
    assert client.delete(url, headers=host).status_code == 204
    assert client.get(url + "/showtimes", headers=admin).json() == []
