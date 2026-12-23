import re
from datetime import date

import pytest

from app import get_initials
from database import db


@pytest.fixture
def demo_id(client):
    return db.get_user_by_email("demo@spendly.com")["id"]


@pytest.fixture
def new_id(client):
    """A user with no expenses."""
    return db.create_user("Asha Rao", "asha@example.com", "s3cret-pass")


def add_expenses(user_id, *expenses):
    """Insert (amount, category, date, description) rows for a user."""
    conn = db.get_db()
    try:
        with conn:
            conn.executemany(
                "INSERT INTO expenses (user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [(user_id, *expense) for expense in expenses],
            )
    finally:
        conn.close()


def run_sql(sql, params):
    conn = db.get_db()
    try:
        with conn:
            conn.execute(sql, params)
    finally:
        conn.close()


def sign_in(client, email="demo@spendly.com", password="demo123"):
    client.post("/login", data={"email": email, "password": password})


def get_page(client):
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


# get_user_by_id

def test_user_by_id(new_id):
    run_sql("UPDATE users SET created_at = ? WHERE id = ?", ("2026-01-15 10:30:00", new_id))

    assert db.get_user_by_id(new_id) == {
        "name": "Asha Rao",
        "email": "asha@example.com",
        "member_since": "January 2026",
    }


def test_user_by_id_not_found(client):
    assert db.get_user_by_id(9999) is None


# get_summary_stats

def test_summary_stats(demo_id):
    stats = db.get_summary_stats(demo_id)

    assert stats["total_spent"] == pytest.approx(5194.25)
    assert stats["transaction_count"] == 8
    assert stats["top_category"] == "Shopping"


def test_summary_stats_without_expenses(new_id):
    assert db.get_summary_stats(new_id) == {
        "total_spent": 0,
        "transaction_count": 0,
        "top_category": "—",
    }


# get_recent_transactions

def test_recent_transactions(demo_id):
    transactions = db.get_recent_transactions(demo_id)
    month = f"{date.today():%b %Y}"

    assert [t["date"] for t in transactions] == [
        f"{day} {month}" for day in (28, 24, 20, 16, 12, 8, 4, 1)
    ]
    assert transactions[0] == {
        "date": f"28 {month}",
        "description": "Birthday card and gift wrap",
        "category": "Other",
        "amount": 200.00,
    }


def test_recent_transactions_without_expenses(new_id):
    assert db.get_recent_transactions(new_id) == []


def test_recent_transactions_limit_and_same_day_order(new_id):
    add_expenses(new_id, *[(n, "Food", "2026-03-05", f"Meal {n}") for n in range(1, 13)])

    descriptions = [t["description"] for t in db.get_recent_transactions(new_id)]
    assert descriptions == [f"Meal {n}" for n in range(12, 2, -1)]
    assert len(db.get_recent_transactions(new_id, limit=3)) == 3
    assert db.get_summary_stats(new_id)["transaction_count"] == 12


def test_missing_description_is_blank(new_id):
    add_expenses(new_id, (10, "Food", "2026-03-05", None))

    assert db.get_recent_transactions(new_id)[0]["description"] == ""


# get_category_breakdown

def test_category_breakdown(demo_id):
    breakdown = db.get_category_breakdown(demo_id)

    # Plain rounding gives 101, so Shopping drops from 37 to 36.
    assert [(c["name"], c["pct"]) for c in breakdown] == [
        ("Shopping", 36),
        ("Bills", 23),
        ("Health", 13),
        ("Food", 12),
        ("Entertainment", 10),
        ("Other", 4),
        ("Transport", 2),
    ]
    assert all(isinstance(c["pct"], int) for c in breakdown)
    assert breakdown[3]["amount"] == pytest.approx(626.25)


def test_category_breakdown_without_expenses(new_id):
    assert db.get_category_breakdown(new_id) == []


def test_tied_categories_agree_with_top_category(new_id):
    add_expenses(
        new_id,
        (50, "Transport", "2026-03-01", "Bus"),
        (50, "Food", "2026-03-02", "Lunch"),
        (50, "Bills", "2026-03-03", "Water"),
    )

    breakdown = db.get_category_breakdown(new_id)
    assert [(c["name"], c["pct"]) for c in breakdown] == [
        ("Bills", 34),
        ("Food", 33),
        ("Transport", 33),
    ]
    assert db.get_summary_stats(new_id)["top_category"] == "Bills"


# GET /profile

def test_profile_requires_login(client):
    response = client.get("/profile")

    assert response.status_code == 302
    assert response.location == "/login"


def test_profile_shows_demo_users_data(client):
    sign_in(client)
    page = get_page(client)
    breakdown = page.split('<ul class="profile-categories">')[1].split("</ul>")[0]
    percentages = [int(p) for p in re.findall(r">(\d+)%<", breakdown)]

    assert "Demo User" in page
    assert "demo@spendly.com" in page
    assert ">DU</span>" in page
    assert "₹5,194.25" in page
    assert page.index("Birthday card and gift wrap") < page.index("Electricity bill")
    assert len(percentages) == 7
    assert sum(percentages) == 100


def test_profile_of_new_user_is_empty(client, new_id):
    sign_in(client, "asha@example.com", "s3cret-pass")
    page = get_page(client)

    assert re.findall(r'<dd class="profile-stat-value">(.*?)</dd>', page) == ["₹0.00", "0", "—"]
    assert ">AR</span>" in page
    assert "No expenses yet." in page
    assert "No spending to show yet." in page
    assert "<progress" not in page


def test_users_only_see_their_own_expenses(client, new_id):
    add_expenses(new_id, (75, "Food", "2026-03-05", "Private lunch"))

    sign_in(client, "asha@example.com", "s3cret-pass")
    page = get_page(client)
    assert "Private lunch" in page
    assert "Running shoes" not in page

    client.get("/logout")
    sign_in(client)
    assert "Private lunch" not in get_page(client)


def test_deleted_user_is_signed_out(client, new_id):
    sign_in(client, "asha@example.com", "s3cret-pass")
    run_sql("DELETE FROM users WHERE id = ?", (new_id,))

    assert client.get("/profile").location == "/login"
    with client.session_transaction() as session:
        assert "user_id" not in session


@pytest.mark.parametrize(
    ("name", "initials"),
    [("Demo User", "DU"), ("asha", "A"), ("Asha Devi Rao", "AR")],
)
def test_initials(name, initials):
    assert get_initials(name) == initials
