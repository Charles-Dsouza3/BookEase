import pytest


ACCOUNT = {"email": "reader@example.com", "password": "a-long-test-password"}


def test_register_then_login(client):
    registration = client.post("/api/auth/register", json=ACCOUNT)
    assert registration.status_code == 201
    assert registration.json()["role"] == "user"
    assert "password" not in registration.json()
    result = client.post("/api/auth/login", json=ACCOUNT)
    assert result.status_code == 200
    assert result.json()["access_token"]
    assert result.json()["role"] == "user"


def test_duplicate_email_conflicts_even_with_different_case(client):
    assert client.post("/api/auth/register", json=ACCOUNT).status_code == 201
    duplicate = dict(ACCOUNT, email=ACCOUNT["email"].upper())
    assert client.post("/api/auth/register", json=duplicate).status_code == 409


def test_login_rejects_wrong_password(client):
    client.post("/api/auth/register", json=ACCOUNT)
    invalid = dict(ACCOUNT, password="wrong-password")
    assert client.post("/api/auth/login", json=invalid).status_code == 401


@pytest.mark.parametrize("change", [
    {"email": "not-an-email"},
    {"password": "short"},
    {"role": "admin"},
])
def test_registration_rejects_invalid_input_and_role_escalation(client, change):
    assert client.post("/api/auth/register", json=ACCOUNT | change).status_code == 422
