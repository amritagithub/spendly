import tempfile
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash

from database import db

# app.py creates and seeds the database on import, so redirect it to a temporary
# file first. This keeps the real expense_tracker.db untouched.
_import_dir = tempfile.TemporaryDirectory()
db.DB_PATH = Path(_import_dir.name) / "import.db"

from app import app  # noqa: E402

VALID = {
    "name": "Asha Rao",
    "email": "asha@example.com",
    "password": "s3cret-pass",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setitem(app.config, "TESTING", True)
    db.init_db()
    db.seed_db()
    return app.test_client()


def fetch_users():
    conn = db.get_db()
    try:
        return conn.execute("SELECT * FROM users ORDER BY id").fetchall()
    finally:
        conn.close()


def test_get_shows_empty_form(client):
    response = client.get("/register")

    assert response.status_code == 200
    assert b"auth-error" not in response.data
    assert response.data.count(b'value=""') == 2


def test_success_redirects_and_flashes_once(client):
    response = client.post("/register", data=VALID)

    assert response.status_code == 302
    assert response.location == "/login"
    assert b"Account created. Please sign in." in client.get("/login").data
    assert b"Account created. Please sign in." not in client.get("/login").data


def test_success_stores_normalised_user_with_hashed_password(client):
    password = "  Padded Pass  "
    client.post(
        "/register",
        data={"name": "  Asha Rao ", "email": " Asha@Example.COM ", "password": password},
    )

    user = fetch_users()[-1]
    assert user["name"] == "Asha Rao"
    assert user["email"] == "asha@example.com"
    assert password not in user["password_hash"]
    assert check_password_hash(user["password_hash"], password)
    assert not check_password_hash(user["password_hash"], password.strip())


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"name": ""}, b"Please enter your full name."),
        ({"name": "   "}, b"Please enter your full name."),
        ({"email": ""}, b"Please enter a valid email address."),
        ({"email": "asha"}, b"Please enter a valid email address."),
        ({"email": "asha@example"}, b"Please enter a valid email address."),
        ({"email": "as ha@example.com"}, b"Please enter a valid email address."),
        ({"password": ""}, b"Password must be at least 8 characters."),
        ({"password": "1234567"}, b"Password must be at least 8 characters."),
        # Only the first failure is shown.
        ({"name": "", "email": "", "password": ""}, b"Please enter your full name."),
    ],
)
def test_invalid_input_is_rejected(client, changes, message):
    response = client.post("/register", data={**VALID, **changes})

    assert response.status_code == 400
    assert message in response.data
    assert response.data.count(b"auth-error") == 1
    assert len(fetch_users()) == 1  # only the seeded demo user


def test_missing_fields_are_rejected(client):
    response = client.post("/register", data={})

    assert response.status_code == 400
    assert b"Please enter your full name." in response.data


def test_eight_character_password_is_accepted(client):
    response = client.post("/register", data={**VALID, "password": "12345678"})

    assert response.status_code == 302
    assert len(fetch_users()) == 2


@pytest.mark.parametrize("email", ["demo@spendly.com", "DEMO@Spendly.com"])
def test_duplicate_email_is_rejected(client, email):
    response = client.post("/register", data={**VALID, "email": email})

    assert response.status_code == 409
    assert b"An account with this email already exists." in response.data
    assert len(fetch_users()) == 1


@pytest.mark.parametrize(
    "changes, status",
    [({"email": "not-an-email"}, 400), ({"email": "demo@spendly.com"}, 409)],
)
def test_error_refills_name_and_email_but_not_password(client, changes, status):
    data = {**VALID, **changes}
    response = client.post("/register", data=data)

    assert response.status_code == status
    assert f'value="{data["name"]}"'.encode() in response.data
    assert f'value="{data["email"]}"'.encode() in response.data
    assert data["password"].encode() not in response.data


def test_refilled_name_is_escaped(client):
    response = client.post(
        "/register",
        data={**VALID, "name": '"><script>alert(1)</script>', "email": "bad"},
    )

    assert b"<script>alert(1)</script>" not in response.data
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in response.data
