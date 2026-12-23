"""Spec tests for Step 5: backend routes for the profile page.

Based on .claude/specs/05-backend-routes-for-profile-page.md. The `client`
fixture from conftest.py gives every test its own seeded temporary database.
"""

import ast
import re
import sqlite3
from html.parser import HTMLParser
from pathlib import Path

import pytest

from database import db

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
NEW_NAME = "Asha Rao"
NEW_EMAIL = "asha@example.com"
NEW_PASSWORD = "s3cret-pass"

SEED_CATEGORY_COUNTS = {
    "Bills": 1,
    "Food": 2,
    "Transport": 1,
    "Entertainment": 1,
    "Health": 1,
    "Shopping": 1,
    "Other": 1,
}


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

class _TextCollector(HTMLParser):
    """Collect the non-blank text nodes inside <body>-level markup."""

    SKIPPED = {"script", "style", "title"}

    def __init__(self):
        super().__init__()
        self.nodes = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIPPED:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIPPED:
            self._skip_depth -= 1

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self._skip_depth:
            self.nodes.append(text)


def text_nodes(response):
    collector = _TextCollector()
    collector.feed(response.get_data(as_text=True))
    return collector.nodes


def page_text(response):
    return " ".join(text_nodes(response))


def compact_amounts(text):
    """Drop thousands separators and any space after the rupee sign."""
    return re.sub(r"₹\s+", "₹", text).replace(",", "")


def percentages(response):
    return [int(value) for value in re.findall(r"(\d+)\s*%", page_text(response))]


def add_expenses(user_id, rows):
    """Insert (amount, category, iso_date, description) rows for a user."""
    conn = db.get_db()
    try:
        with conn:
            conn.executemany(
                "INSERT INTO expenses (user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [(user_id, *row) for row in rows],
            )
    finally:
        conn.close()


def set_created_at(user_id, created_at):
    conn = db.get_db()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET created_at = ? WHERE id = ?", (created_at, user_id)
            )
    finally:
        conn.close()


def log_in(client, email, password):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, "Expected the login to succeed"
    return client


# ------------------------------------------------------------------ #
# Fixtures                                                            #
# ------------------------------------------------------------------ #

@pytest.fixture
def demo_id(client):
    return db.get_user_by_email(DEMO_EMAIL)["id"]


@pytest.fixture
def new_user_id(client):
    """A user with no expenses."""
    return db.create_user(NEW_NAME, NEW_EMAIL, NEW_PASSWORD)


@pytest.fixture
def demo_profile(client):
    log_in(client, DEMO_EMAIL, DEMO_PASSWORD)
    response = client.get("/profile")
    assert response.status_code == 200, "Expected the demo profile to load"
    return response


# ------------------------------------------------------------------ #
# get_user_by_id                                                      #
# ------------------------------------------------------------------ #

class TestGetUserById:
    def test_get_user_by_id_valid_id_returns_name_and_email(self, demo_id):
        user = db.get_user_by_id(demo_id)

        assert isinstance(user, dict), "Expected a dict"
        assert user["name"] == "Demo User"
        assert user["email"] == DEMO_EMAIL

    @pytest.mark.parametrize(
        "created_at, expected",
        [
            ("2026-01-15 10:30:00", "January 2026"),
            ("2025-12-31 23:59:59", "December 2025"),
            ("2024-09-01 00:00:00", "September 2024"),
        ],
    )
    def test_get_user_by_id_member_since_is_month_and_year_of_created_at(
        self, new_user_id, created_at, expected
    ):
        set_created_at(new_user_id, created_at)

        assert db.get_user_by_id(new_user_id)["member_since"] == expected

    def test_get_user_by_id_unknown_id_returns_none(self, client):
        assert db.get_user_by_id(999999) is None

    def test_get_user_by_id_sql_injection_string_returns_none(self, client):
        assert db.get_user_by_id("1 OR 1=1") is None, "Input must not be run as SQL"


# ------------------------------------------------------------------ #
# get_summary_stats                                                   #
# ------------------------------------------------------------------ #

class TestGetSummaryStats:
    def test_get_summary_stats_seed_user_returns_seed_totals(self, demo_id):
        stats = db.get_summary_stats(demo_id)

        assert stats["total_spent"] == pytest.approx(5194.25)
        assert stats["transaction_count"] == 8
        assert stats["top_category"] == "Shopping"

    def test_get_summary_stats_top_category_uses_category_total_not_single_expense(
        self, new_user_id
    ):
        add_expenses(
            new_user_id,
            [
                (500.0, "Shopping", "2026-03-01", "Jacket"),
                (300.0, "Food", "2026-03-02", "Groceries"),
                (300.0, "Food", "2026-03-03", "Dinner"),
            ],
        )

        assert db.get_summary_stats(new_user_id)["top_category"] == "Food"

    def test_get_summary_stats_no_expenses_returns_zeros_and_dash(self, new_user_id):
        assert db.get_summary_stats(new_user_id) == {
            "total_spent": 0,
            "transaction_count": 0,
            "top_category": "—",
        }

    def test_get_summary_stats_ignores_other_users_expenses(self, new_user_id):
        add_expenses(new_user_id, [(42.0, "Food", "2026-03-01", "Lunch")])

        stats = db.get_summary_stats(new_user_id)

        assert stats["total_spent"] == pytest.approx(42.0)
        assert stats["transaction_count"] == 1
        assert stats["top_category"] == "Food"


# ------------------------------------------------------------------ #
# get_recent_transactions                                             #
# ------------------------------------------------------------------ #

class TestGetRecentTransactions:
    def test_get_recent_transactions_items_have_required_fields(self, demo_id):
        transactions = db.get_recent_transactions(demo_id)

        assert len(transactions) == 8
        for item in transactions:
            assert isinstance(item, dict), "Expected each item to be a dict"
            assert {"date", "description", "category", "amount"} <= item.keys()

    def test_get_recent_transactions_orders_by_date_not_insertion(self, new_user_id):
        add_expenses(
            new_user_id,
            [
                (20.0, "Food", "2026-02-15", "middle"),
                (30.0, "Bills", "2026-03-20", "newest"),
                (10.0, "Other", "2025-12-31", "oldest"),
            ],
        )

        transactions = db.get_recent_transactions(new_user_id)

        assert [t["description"] for t in transactions] == ["newest", "middle", "oldest"]
        assert [t["category"] for t in transactions] == ["Bills", "Food", "Other"]
        assert [t["amount"] for t in transactions] == pytest.approx([30.0, 20.0, 10.0])

    @pytest.mark.parametrize("kwargs, expected_count", [({}, 10), ({"limit": 3}, 3)])
    def test_get_recent_transactions_limit_keeps_newest(
        self, new_user_id, kwargs, expected_count
    ):
        add_expenses(
            new_user_id,
            [(1.0, "Food", f"2026-03-{day:02d}", f"day {day}") for day in range(1, 13)],
        )

        transactions = db.get_recent_transactions(new_user_id, **kwargs)

        assert [t["description"] for t in transactions] == [
            f"day {day}" for day in range(12, 12 - expected_count, -1)
        ]

    def test_get_recent_transactions_no_expenses_returns_empty_list(self, new_user_id):
        assert db.get_recent_transactions(new_user_id) == []


# ------------------------------------------------------------------ #
# get_category_breakdown                                              #
# ------------------------------------------------------------------ #

class TestGetCategoryBreakdown:
    def test_get_category_breakdown_seed_user_is_sorted_and_sums_to_100(self, demo_id):
        breakdown = db.get_category_breakdown(demo_id)

        assert {item["name"] for item in breakdown} == set(SEED_CATEGORY_COUNTS)
        assert len(breakdown) == 7
        amounts = [item["amount"] for item in breakdown]
        assert amounts == sorted(amounts, reverse=True), "Expected largest first"
        assert sum(amounts) == pytest.approx(5194.25)
        assert all(type(item["pct"]) is int for item in breakdown)
        assert sum(item["pct"] for item in breakdown) == 100

    def test_get_category_breakdown_combines_expenses_in_same_category(
        self, new_user_id
    ):
        add_expenses(
            new_user_id,
            [
                (100.0, "Food", "2026-03-01", "a"),
                (500.0, "Bills", "2026-03-02", "b"),
                (150.0, "Food", "2026-03-03", "c"),
                (250.0, "Health", "2026-03-04", "d"),
            ],
        )

        breakdown = db.get_category_breakdown(new_user_id)

        assert [item["name"] for item in breakdown][0] == "Bills"
        assert {item["name"]: item["amount"] for item in breakdown} == pytest.approx(
            {"Bills": 500.0, "Food": 250.0, "Health": 250.0}
        )
        assert {item["name"]: item["pct"] for item in breakdown} == {
            "Bills": 50,
            "Food": 25,
            "Health": 25,
        }

    @pytest.mark.parametrize(
        "amounts, expected_pcts",
        [
            # Rounded values total 99, so the largest gains 1.
            ((334, 333, 333), [34, 33, 33]),
            # Rounded values total 101, so the largest loses 1.
            ((406, 306, 288), [40, 31, 29]),
        ],
    )
    def test_get_category_breakdown_largest_category_absorbs_remainder(
        self, new_user_id, amounts, expected_pcts
    ):
        add_expenses(
            new_user_id,
            [
                (amount, category, "2026-03-01", category)
                for amount, category in zip(amounts, ("Bills", "Food", "Health"))
            ],
        )

        breakdown = db.get_category_breakdown(new_user_id)

        assert [item["pct"] for item in breakdown] == expected_pcts

    def test_get_category_breakdown_single_category_is_100_percent(self, new_user_id):
        add_expenses(new_user_id, [(0.01, "Food", "2026-03-01", "tiny")])

        breakdown = db.get_category_breakdown(new_user_id)

        assert [(item["name"], item["pct"]) for item in breakdown] == [("Food", 100)]

    def test_get_category_breakdown_no_expenses_returns_empty_list(self, new_user_id):
        assert db.get_category_breakdown(new_user_id) == []


# ------------------------------------------------------------------ #
# Implementation rules stated in the spec                             #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize(
    "helper_name",
    [
        "get_user_by_id",
        "get_summary_stats",
        "get_recent_transactions",
        "get_category_breakdown",
    ],
)
def test_query_helper_uses_get_db_and_closes_connection(
    demo_id, monkeypatch, helper_name
):
    real_get_db = db.get_db
    opened = []

    def tracking_get_db():
        conn = real_get_db()
        opened.append(conn)
        return conn

    monkeypatch.setattr(db, "get_db", tracking_get_db)

    getattr(db, helper_name)(demo_id)

    assert opened, "Expected the helper to call get_db()"
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


def test_database_module_has_no_flask_imports():
    tree = ast.parse((PROJECT_ROOT / "database" / "db.py").read_text(encoding="utf-8"))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")

    assert not [name for name in imported if name.split(".")[0] == "flask"]


def test_profile_template_extends_base():
    source = (PROJECT_ROOT / "templates" / "profile.html").read_text(encoding="utf-8")

    assert re.search(r"{%-?\s*extends\s+[\"']base\.html[\"']", source)


# ------------------------------------------------------------------ #
# GET /profile                                                        #
# ------------------------------------------------------------------ #

class TestProfileRoute:
    def test_profile_unauthenticated_redirects_to_login(self, client):
        response = client.get("/profile")

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")

    def test_profile_seed_user_shows_name_and_email(self, demo_profile):
        text = page_text(demo_profile)

        assert "Demo User" in text
        assert DEMO_EMAIL in text

    def test_profile_seed_user_shows_total_spent_in_rupees(self, demo_profile):
        assert "₹5,194.25" in re.sub(r"₹\s+", "₹", page_text(demo_profile))

    def test_profile_seed_user_shows_transaction_count(self, demo_profile):
        assert "8" in text_nodes(demo_profile), "Expected a transaction count of 8"

    def test_profile_seed_user_shows_each_category_in_list_and_breakdown(
        self, demo_profile
    ):
        nodes = text_nodes(demo_profile)

        for category, expense_count in SEED_CATEGORY_COUNTS.items():
            # One per transaction row, plus one in the breakdown. Shopping
            # must also appear once more as the top category.
            expected = expense_count + 1 + (category == "Shopping")
            assert nodes.count(category) >= expected, f"Missing {category}"

    def test_profile_seed_user_percentages_add_up_to_100(self, demo_profile):
        values = percentages(demo_profile)

        assert len(values) == 7, "Expected one percentage per category"
        assert sum(values) == 100

    def test_profile_seed_user_lists_transactions_newest_first(
        self, demo_id, demo_profile
    ):
        conn = db.get_db()
        try:
            descriptions = [
                row["description"]
                for row in conn.execute(
                    "SELECT description FROM expenses WHERE user_id = ? "
                    "ORDER BY date DESC",
                    (demo_id,),
                )
            ]
        finally:
            conn.close()
        text = page_text(demo_profile)

        assert len(descriptions) == 8
        assert all(description in text for description in descriptions)
        positions = [text.index(description) for description in descriptions]
        assert positions == sorted(positions), "Expected newest first"

    def test_profile_every_amount_has_rupee_symbol(self, demo_profile):
        text = page_text(demo_profile)
        amounts = re.findall(r"(₹\s*)?(\d[\d,]*\.\d{2})", text)

        assert amounts, "Expected amounts on the page"
        assert not [value for symbol, value in amounts if not symbol]
        assert "$" not in text and "£" not in text

    def test_profile_has_no_inline_styles(self, demo_profile):
        html = demo_profile.get_data(as_text=True)

        assert not re.search(r"<[^>]*\sstyle\s*=", html)
        assert "<style" not in html

    def test_profile_shows_member_since(self, client, new_user_id):
        set_created_at(new_user_id, "2024-09-05 08:00:00")
        log_in(client, NEW_EMAIL, NEW_PASSWORD)

        assert "September 2024" in page_text(client.get("/profile"))

    def test_profile_newly_registered_user_shows_empty_state(self, client):
        registration = client.post(
            "/register",
            data={"name": NEW_NAME, "email": NEW_EMAIL, "password": NEW_PASSWORD},
        )
        assert registration.status_code == 302, "Expected registration to succeed"
        log_in(client, NEW_EMAIL, NEW_PASSWORD)

        response = client.get("/profile")

        assert response.status_code == 200
        nodes = text_nodes(response)
        text = page_text(response)
        assert NEW_NAME in text
        assert NEW_EMAIL in text
        assert "₹0.00" in re.sub(r"₹\s+", "₹", text)
        assert "0" in nodes, "Expected a transaction count of 0"
        assert not set(SEED_CATEGORY_COUNTS) & set(nodes)
        assert percentages(response) == []

    def test_profile_shows_only_the_signed_in_users_data(self, client, new_user_id):
        add_expenses(new_user_id, [(77.7, "Food", "2026-03-01", "Asha private lunch")])
        log_in(client, NEW_EMAIL, NEW_PASSWORD)

        response = client.get("/profile")
        text = compact_amounts(page_text(response))

        assert NEW_NAME in text
        assert "Asha private lunch" in text
        assert "₹77.70" in text
        assert DEMO_EMAIL not in text
        assert "Running shoes" not in text
        assert "₹5194.25" not in text

    def test_profile_reflects_expense_added_after_previous_visit(
        self, client, new_user_id
    ):
        log_in(client, NEW_EMAIL, NEW_PASSWORD)
        before = page_text(client.get("/profile"))
        add_expenses(new_user_id, [(1234.5, "Health", "2026-03-01", "Dentist visit")])

        after = compact_amounts(page_text(client.get("/profile")))

        assert "Dentist visit" not in before
        assert "Dentist visit" in after
        assert "₹1234.50" in after
