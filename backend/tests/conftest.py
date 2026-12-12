import os
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timedelta, timezone

from ticket_app.auth import create_user
from ticket_app.main import create_app

TEST_SECRET = "test-secret-only-not-for-use-outside-tests"


@pytest.fixture
def db_path(tmp_path):
    postgres_url = os.environ.get("TEST_POSTGRES_URL")
    if not postgres_url:
        yield tmp_path / "test.sqlite3"
        return

    import psycopg
    from psycopg import sql

    name = f"test_{uuid4().hex}"
    schema = sql.Identifier(name)
    separator = "&" if "?" in postgres_url else "?"
    with psycopg.connect(postgres_url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        options = urlencode({"options": f"-csearch_path={name}"})
        try:
            yield postgres_url + separator + options
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


@pytest.fixture
def client(db_path):
    with TestClient(create_app(db_path, TEST_SECRET)) as test_client:
        yield test_client


@pytest.fixture
def sign_in(client):
    def headers(email):
        account = {"email": email, "password": "a-long-test-password"}
        login = client.post("/api/auth/login", json=account)
        assert login.status_code == 200
        return {"Authorization": f"Bearer {login.json()['access_token']}"}
    return headers


@pytest.fixture
def admin(db_path, client, sign_in):
    create_user(db_path, "admin@example.com", "a-long-test-password", "admin")
    return sign_in("admin@example.com")


@pytest.fixture
def customer(client, sign_in):
    client.post("/api/auth/register", json={
        "email": "customer@example.com", "password": "a-long-test-password",
    })
    return sign_in("customer@example.com")


@pytest.fixture
def event_data():
    return {
        "code": "JAZZ-01", "name": "Jazz Under the Stars", "venue": "City Hall",
        "category": "Concert",
        "starts_at": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
        "ticket_price": "199.95", "seats_available": 5,
    }
