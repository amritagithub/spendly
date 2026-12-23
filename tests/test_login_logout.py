import pytest

from database import db

DEMO = {"email": "demo@spendly.com", "password": "demo123"}
SIGNED_OUT_MESSAGE = b"You have been signed out."
SIGN_UP_PROMPTS = [b"Start tracking free", b"Create free account", b"Ready to take control?"]


def sign_in(client, **changes):
    return client.post("/login", data={**DEMO, **changes})


def assert_signed_out(client):
    page = client.get("/").data
    assert b"Get started" in page
    assert b"Sign in" in page
    assert b"Sign out" not in page
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_get_shows_form_when_signed_out(client):
    response = client.get("/login")

    assert response.status_code == 200
    assert b'action="/login"' in response.data
    assert b"auth-error" not in response.data


def test_success_starts_session_and_updates_nav(client):
    response = sign_in(client)

    assert response.status_code == 302
    assert response.location == "/profile"
    with client.session_transaction() as session:
        assert dict(session) == {
            "user_id": db.get_user_by_email(DEMO["email"])["id"],
            "user_name": "Demo User",
        }

    page = client.get("/").data
    assert b"Demo User" in page
    assert b"Sign out" in page
    assert b"Sign in" not in page
    assert b"Get started" not in page


def test_email_is_trimmed_and_case_insensitive(client):
    assert sign_in(client, email="  DEMO@Spendly.com  ").status_code == 302


@pytest.mark.parametrize("password", ["s3cret-pass", "  Padded Pass  ", " " * 8])
def test_registered_account_can_sign_in(client, password):
    email = "asha@example.com"
    client.post("/register", data={"name": "Asha Rao", "email": email, "password": password})

    # The password is compared exactly, including any surrounding spaces.
    assert sign_in(client, email=email, password=password + " ").status_code == 401
    assert sign_in(client, email=email, password=password).status_code == 302
    assert b"Asha Rao" in client.get("/").data


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "wrong-password"},
        {"password": "DEMO123"},
        {"email": "nobody@example.com"},
        {"email": "' OR '1'='1"},
    ],
)
def test_wrong_credentials_get_the_same_error(client, changes):
    response = sign_in(client, **changes)

    assert response.status_code == 401
    assert b"Incorrect email or password." in response.data
    assert_signed_out(client)


@pytest.mark.parametrize(
    "data",
    [
        {},
        {**DEMO, "email": ""},
        {**DEMO, "email": "   "},
        {**DEMO, "password": ""},
        {"email": DEMO["email"]},
    ],
)
def test_blank_or_missing_fields_are_rejected(client, data):
    response = client.post("/login", data=data)

    assert response.status_code == 400
    assert b"Please enter your email and password." in response.data
    assert_signed_out(client)


@pytest.mark.parametrize("password, status", [("", 400), ("wrong-password", 401)])
def test_error_refills_email_but_not_password(client, password, status):
    response = sign_in(client, password=password)

    assert response.status_code == status
    assert b'value="demo@spendly.com"' in response.data
    assert b"wrong-password" not in response.data


def test_stays_signed_in_across_requests(client):
    sign_in(client)

    for _ in range(3):
        assert b"Sign out" in client.get("/").data


@pytest.mark.parametrize("path", ["/login", "/register"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_signed_in_user_is_redirected_from_auth_pages(client, path, method):
    sign_in(client)

    response = getattr(client, method)(path)

    assert response.status_code == 302
    assert response.location == "/"


def test_landing_hides_sign_up_prompts_when_signed_in(client):
    signed_out_page = client.get("/").data
    sign_in(client)
    signed_in_page = client.get("/").data

    for prompt in SIGN_UP_PROMPTS:
        assert prompt in signed_out_page
        assert prompt not in signed_in_page


def test_logout_ends_session_and_shows_message_once(client):
    sign_in(client)

    response = client.get("/logout")

    assert response.status_code == 302
    assert response.location == "/login"
    assert SIGNED_OUT_MESSAGE in client.get("/login").data
    assert SIGNED_OUT_MESSAGE not in client.get("/login").data
    assert_signed_out(client)


def test_logout_when_signed_out_is_harmless(client):
    response = client.get("/logout", follow_redirects=True)

    assert response.status_code == 200
    assert_signed_out(client)


def test_name_is_escaped_in_nav(client):
    db.create_user('"><script>alert(1)</script>', "script@example.com", "s3cret-pass")
    sign_in(client, email="script@example.com", password="s3cret-pass")

    page = client.get("/").data

    assert b"<script>alert(1)</script>" not in page
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in page
