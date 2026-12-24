"""Spec tests for Step 6: date filter on the profile page.

Based on .claude/specs/06-add-date-filter.md. The `client` fixture from
conftest.py gives every test its own seeded temporary database. Custom ranges
use fixed 2024 dates, and preset dates are read from the links on the page, so
the results do not depend on the day the tests run.
"""

import re
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest

from app import get_date_presets, months_before
from database import db

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
NEW_NAME = "Asha Rao"
NEW_EMAIL = "asha@example.com"
NEW_PASSWORD = "s3cret-pass"

PRESET_LABELS = ["This Month", "Last 3 Months", "Last 6 Months", "All Time"]
DATED_PRESETS = PRESET_LABELS[:3]
FLASH_MESSAGE = "Start date must be before end date."

RANGE_FROM = "2024-03-01"
RANGE_TO = "2024-03-10"
RANGE = {"date_from": RANGE_FROM, "date_to": RANGE_TO}

# (amount, category, iso_date, description), inserted out of date order.
EXPENSES = [
    (200.0, "Bills", "2024-03-05", "middle-of-range"),
    (999.0, "Shopping", "2024-03-11", "day-after-range"),
    (100.0, "Food", "2024-03-01", "first-day-of-range"),
    (700.0, "Transport", "2024-02-29", "day-before-range"),
    (50.0, "Health", "2024-03-10", "last-day-of-range"),
]
IN_RANGE = ["last-day-of-range", "middle-of-range", "first-day-of-range"]
ALL_NEWEST_FIRST = ["day-after-range", *IN_RANGE, "day-before-range"]


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

class _Page(HTMLParser):
    """Collect the text nodes, links, forms and inputs of a page."""

    def __init__(self, html):
        super().__init__()
        self.nodes = []
        self.links = {}
        self.forms = []
        self.inputs = {}
        self._link = None
        self._skip_depth = 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "title"):
            self._skip_depth += 1
        elif tag == "a":
            self._link = (attrs, [])
        elif tag == "form":
            self.forms.append(attrs)
        elif tag == "input" and "name" in attrs:
            self.inputs[attrs["name"]] = attrs

    def handle_endtag(self, tag):
        if tag in ("script", "style", "title"):
            self._skip_depth -= 1
        elif tag == "a" and self._link:
            attrs, words = self._link
            self.links[" ".join(words)] = attrs
            self._link = None

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self._skip_depth:
            self.nodes.append(text)
            if self._link:
                self._link[1].append(text)

    def stat(self, label):
        return self.nodes[self.nodes.index(label) + 1].replace(",", "")

    def stats(self):
        return tuple(
            self.stat(label)
            for label in ("Total spent", "Transactions", "Top category")
        )

    def descriptions(self):
        """Descriptions in the transaction table, in display order."""
        if "Amount" not in self.nodes:
            return []
        start = self.nodes.index("Amount") + 1
        end = self.nodes.index("Spending by category")
        return self.nodes[start:end][1::4]

    def breakdown(self):
        """(category, amount, percentage) for each row of the breakdown."""
        nodes = self.nodes[self.nodes.index("Spending by category"):]
        return [
            (nodes[i - 2], nodes[i - 1].replace(",", ""), int(node[:-1]))
            for i, node in enumerate(nodes)
            if re.fullmatch(r"\d+%", node)
        ]

    def active_presets(self):
        return [
            label
            for label in PRESET_LABELS
            if self.links[label].get("aria-current") == "true"
        ]

    def custom_range_is_active(self):
        for form in self.forms:
            classes = form.get("class", "").split()
            if "profile-range" in classes:
                return "is-active" in classes
        raise AssertionError("Expected a form with class profile-range")

    def range_values(self):
        return tuple(
            self.inputs[name].get("value", "") for name in ("date_from", "date_to")
        )


def get_page(client, url="/profile", **params):
    response = client.get(url, query_string=params or None)
    assert response.status_code == 200, "Expected the profile page to load"
    return _Page(response.get_data(as_text=True))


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


def expense_count():
    conn = db.get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
    finally:
        conn.close()


def log_in(client, email, password):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, "Expected the login to succeed"


def assert_filtered_to_range(page):
    assert page.stats() == ("₹350.00", "3", "Bills")
    assert page.descriptions() == IN_RANGE
    assert page.breakdown() == [
        ("Bills", "₹200.00", 57),
        ("Food", "₹100.00", 29),
        ("Health", "₹50.00", 14),
    ]


def assert_unfiltered(page):
    assert page.stats() == ("₹2049.00", "5", "Shopping")
    assert page.descriptions() == ALL_NEWEST_FIRST
    assert len(page.breakdown()) == 5
    assert page.active_presets() == ["All Time"]
    assert not page.custom_range_is_active()
    assert page.range_values() == ("", "")


# ------------------------------------------------------------------ #
# Fixtures                                                            #
# ------------------------------------------------------------------ #

@pytest.fixture
def demo_id(client):
    return db.get_user_by_email(DEMO_EMAIL)["id"]


@pytest.fixture
def new_user_id(client):
    """A signed-in user with no expenses."""
    user_id = db.create_user(NEW_NAME, NEW_EMAIL, NEW_PASSWORD)
    log_in(client, NEW_EMAIL, NEW_PASSWORD)
    return user_id


@pytest.fixture
def user_id(new_user_id):
    """A signed-in user with fixed-date expenses in and around RANGE."""
    add_expenses(new_user_id, EXPENSES)
    return new_user_id


# ------------------------------------------------------------------ #
# Preset date calculations                                            #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize(
    "day, months, expected",
    [
        (date(2026, 5, 15), 3, date(2026, 2, 15)),
        (date(2026, 5, 31), 3, date(2026, 2, 28)),
        (date(2024, 5, 31), 3, date(2024, 2, 29)),
        (date(2024, 8, 29), 6, date(2024, 2, 29)),
        (date(2025, 8, 31), 6, date(2025, 2, 28)),
        (date(2026, 12, 31), 6, date(2026, 6, 30)),
        (date(2026, 2, 10), 3, date(2025, 11, 10)),
        (date(2026, 1, 15), 6, date(2025, 7, 15)),
        (date(2026, 3, 1), 3, date(2025, 12, 1)),
    ],
)
def test_months_before_clamps_day_and_crosses_years(day, months, expected):
    assert months_before(day, months) == expected


@pytest.mark.parametrize(
    "today, month_start, month_end, three_back, six_back",
    [
        ("2026-05-15", "2026-05-01", "2026-05-31", "2026-02-15", "2025-11-15"),
        ("2026-05-31", "2026-05-01", "2026-05-31", "2026-02-28", "2025-11-30"),
        ("2024-02-10", "2024-02-01", "2024-02-29", "2023-11-10", "2023-08-10"),
        ("2025-02-28", "2025-02-01", "2025-02-28", "2024-11-28", "2024-08-28"),
        ("2026-01-01", "2026-01-01", "2026-01-31", "2025-10-01", "2025-07-01"),
        ("2026-12-31", "2026-12-01", "2026-12-31", "2026-09-30", "2026-06-30"),
    ],
)
def test_get_date_presets_returns_expected_ranges(
    today, month_start, month_end, three_back, six_back
):
    presets = get_date_presets(date.fromisoformat(today))

    assert [(p["label"], p["date_from"], p["date_to"]) for p in presets] == [
        ("This Month", month_start, month_end),
        ("Last 3 Months", three_back, today),
        ("Last 6 Months", six_back, today),
        ("All Time", None, None),
    ]


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

class TestQueryHelpers:
    def test_summary_stats_range_is_inclusive(self, user_id):
        assert db.get_summary_stats(user_id, **RANGE) == {
            "total_spent": pytest.approx(350.0),
            "transaction_count": 3,
            "top_category": "Bills",
        }

    def test_recent_transactions_range_is_inclusive_and_newest_first(self, user_id):
        transactions = db.get_recent_transactions(user_id, **RANGE)

        assert [t["description"] for t in transactions] == IN_RANGE

    def test_category_breakdown_recalculates_for_range(self, user_id):
        breakdown = db.get_category_breakdown(user_id, **RANGE)

        assert [(c["name"], c["amount"], c["pct"]) for c in breakdown] == [
            ("Bills", 200.0, 57),
            ("Food", 100.0, 29),
            ("Health", 50.0, 14),
        ]

    def test_equal_bounds_select_one_day(self, user_id):
        day = {"date_from": "2024-03-05", "date_to": "2024-03-05"}

        assert db.get_summary_stats(user_id, **day)["transaction_count"] == 1
        assert len(db.get_recent_transactions(user_id, **day)) == 1
        assert [c["name"] for c in db.get_category_breakdown(user_id, **day)] == [
            "Bills"
        ]

    @pytest.mark.parametrize(
        "bounds",
        [
            {"date_from": None, "date_to": None},
            {"date_from": RANGE_FROM},
            {"date_to": RANGE_TO},
        ],
        ids=["no-bounds", "from-only", "to-only"],
    )
    @pytest.mark.parametrize(
        "helper_name",
        ["get_summary_stats", "get_recent_transactions", "get_category_breakdown"],
    )
    def test_missing_bound_leaves_helper_unfiltered(
        self, user_id, helper_name, bounds
    ):
        helper = getattr(db, helper_name)

        assert helper(user_id, **bounds) == helper(user_id)

    def test_empty_range_returns_empty_results(self, user_id):
        empty = {"date_from": "2020-01-01", "date_to": "2020-12-31"}

        assert db.get_summary_stats(user_id, **empty) == {
            "total_spent": 0,
            "transaction_count": 0,
            "top_category": "—",
        }
        assert db.get_recent_transactions(user_id, **empty) == []
        assert db.get_category_breakdown(user_id, **empty) == []

    def test_range_never_includes_other_users_expenses(self, user_id, demo_id):
        add_expenses(demo_id, [(5000.0, "Other", "2024-03-05", "demo-private")])

        assert db.get_summary_stats(user_id, **RANGE)["total_spent"] == pytest.approx(
            350.0
        )
        assert [
            t["description"] for t in db.get_recent_transactions(user_id, **RANGE)
        ] == IN_RANGE
        assert "Other" not in [
            c["name"] for c in db.get_category_breakdown(user_id, **RANGE)
        ]

    @pytest.mark.parametrize("kwargs, count", [({}, 10), ({"limit": 3}, 3)])
    def test_limit_applies_within_range(self, new_user_id, kwargs, count):
        add_expenses(
            new_user_id,
            [(1.0, "Food", f"2024-03-{day:02d}", f"day {day}") for day in range(1, 13)]
            + [(1.0, "Food", "2024-04-01", "newer but outside")],
        )

        transactions = db.get_recent_transactions(
            new_user_id, date_from="2024-03-01", date_to="2024-03-31", **kwargs
        )

        assert [t["description"] for t in transactions] == [
            f"day {day}" for day in range(12, 12 - count, -1)
        ]

    def test_filtered_percentages_sum_to_100_after_rounding(self, new_user_id):
        add_expenses(
            new_user_id,
            [
                (100.0, "Bills", "2024-03-02", "a"),
                (100.0, "Food", "2024-03-03", "b"),
                (100.0, "Health", "2024-03-04", "c"),
                (900.0, "Other", "2024-04-01", "outside"),
            ],
        )

        breakdown = db.get_category_breakdown(new_user_id, **RANGE)

        assert [c["pct"] for c in breakdown] == [34, 33, 33]

    def test_sql_in_date_value_is_not_executed(self, user_id):
        before = expense_count()
        injected = {"date_from": "2024-01-01' OR '1'='1", "date_to": "2024-01-01"}

        assert db.get_summary_stats(user_id, **injected)["transaction_count"] == 0
        assert db.get_recent_transactions(user_id, **injected) == []
        assert db.get_category_breakdown(user_id, **injected) == []
        assert expense_count() == before


# ------------------------------------------------------------------ #
# GET /profile: unfiltered view and custom ranges                     #
# ------------------------------------------------------------------ #

class TestCustomRange:
    def test_signed_out_request_with_dates_redirects_to_login(self, client):
        response = client.get("/profile", query_string=RANGE)

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")

    def test_no_params_shows_all_expenses(self, client, user_id):
        assert_unfiltered(get_page(client))

    def test_no_params_shows_the_seeded_demo_totals(self, client):
        log_in(client, DEMO_EMAIL, DEMO_PASSWORD)

        page = get_page(client)

        assert page.stats() == ("₹5194.25", "8", "Shopping")
        assert len(page.descriptions()) == 8
        assert sum(pct for _, _, pct in page.breakdown()) == 100

    def test_valid_range_filters_all_three_sections(self, client, user_id):
        page = get_page(client, **RANGE)

        assert_filtered_to_range(page)

    def test_valid_range_highlights_and_refills_the_custom_form(
        self, client, user_id
    ):
        page = get_page(client, **RANGE)

        assert page.custom_range_is_active()
        assert page.active_presets() == []
        assert page.range_values() == (RANGE_FROM, RANGE_TO)

    def test_equal_dates_are_a_one_day_range(self, client, user_id):
        page = get_page(client, date_from="2024-03-05", date_to="2024-03-05")

        assert page.stats() == ("₹200.00", "1", "Bills")
        assert page.descriptions() == ["middle-of-range"]
        assert page.breakdown() == [("Bills", "₹200.00", 100)]
        assert FLASH_MESSAGE not in page.nodes

    def test_unpadded_dates_are_treated_as_padded(self, client, user_id):
        # As plain strings these two would compare the wrong way round.
        page = get_page(client, date_from="2024-3-2", date_to="2024-3-10")

        assert page.descriptions() == ["last-day-of-range", "middle-of-range"]
        assert page.stats() == ("₹250.00", "2", "Bills")
        assert page.range_values() == ("2024-03-02", "2024-03-10")
        assert FLASH_MESSAGE not in page.nodes

    def test_every_amount_keeps_the_rupee_symbol(self, client, user_id):
        page = get_page(client, **RANGE)

        amounts = re.findall(r"(₹\s*)?(\d[\d,]*\.\d{2})", " ".join(page.nodes))

        assert len(amounts) == 7, "Expected the total, 3 rows and 3 categories"
        assert all(symbol for symbol, _ in amounts)

    def test_range_hides_other_users_expenses(self, client, user_id, demo_id):
        add_expenses(demo_id, [(5000.0, "Other", "2024-03-05", "demo-private")])

        assert_filtered_to_range(get_page(client, **RANGE))

    def test_empty_range_shows_zero_state(self, client, user_id):
        page = get_page(client, date_from="2020-01-01", date_to="2020-12-31")

        assert page.stats() == ("₹0.00", "0", "—")
        assert page.descriptions() == []
        assert page.breakdown() == []
        assert FLASH_MESSAGE not in page.nodes
        assert page.custom_range_is_active()

    @pytest.mark.parametrize(
        "params",
        [{"date_from": RANGE_FROM}, {"date_to": RANGE_TO}],
        ids=["from-only", "to-only"],
    )
    def test_one_sided_range_is_unfiltered_without_flash(
        self, client, user_id, params
    ):
        page = get_page(client, **params)

        assert_unfiltered(page)
        assert FLASH_MESSAGE not in page.nodes

    @pytest.mark.parametrize("bad_param", ["date_from", "date_to"])
    @pytest.mark.parametrize(
        "bad_value",
        [
            "",
            "not-a-date",
            "01/03/2024",
            "2024-13-01",
            "2024-02-30",
            "2023-02-29",
            "2024-03-01T00:00:00",
            "2024-03-01' OR '1'='1",
            "'; DROP TABLE expenses; --",
            "9" * 2000,
        ],
        ids=[
            "empty",
            "text",
            "slashes",
            "month-13",
            "feb-30",
            "non-leap-feb-29",
            "datetime",
            "sql-or",
            "sql-drop",
            "very-long",
        ],
    )
    def test_malformed_date_is_unfiltered_without_flash(
        self, client, user_id, bad_param, bad_value
    ):
        before = expense_count()

        page = get_page(client, **{**RANGE, bad_param: bad_value})

        assert_unfiltered(page)
        assert FLASH_MESSAGE not in page.nodes
        assert expense_count() == before

    @pytest.mark.parametrize(
        "date_from, date_to",
        [
            (RANGE_TO, RANGE_FROM),
            ("2024-03-02", "2024-03-01"),
            ("2025-01-01", "2024-12-31"),
            ("2024-3-10", "2024-3-2"),
        ],
    )
    def test_reversed_range_flashes_and_shows_unfiltered_view(
        self, client, user_id, date_from, date_to
    ):
        page = get_page(client, date_from=date_from, date_to=date_to)

        assert page.nodes.count(FLASH_MESSAGE) == 1
        assert_unfiltered(page)

    def test_reversed_range_flash_is_gone_on_next_request(self, client, user_id):
        first = get_page(client, date_from=RANGE_TO, date_to=RANGE_FROM)
        second = get_page(client)

        assert FLASH_MESSAGE in first.nodes
        assert FLASH_MESSAGE not in second.nodes


# ------------------------------------------------------------------ #
# GET /profile: quick-select presets                                  #
# ------------------------------------------------------------------ #

class TestPresets:
    def test_preset_links_point_at_profile_with_todays_ranges(
        self, client, new_user_id
    ):
        before = date.today()
        page = get_page(client)
        after = date.today()

        def expected(today):
            return [
                (
                    preset["label"],
                    {
                        key: [preset[key]]
                        for key in ("date_from", "date_to")
                        if preset[key]
                    },
                )
                for preset in get_date_presets(today)
            ]

        actual = [
            (label, parse_qs(urlsplit(page.links[label]["href"]).query))
            for label in PRESET_LABELS
        ]

        # Either day is right if midnight passed during the request.
        assert actual in (expected(before), expected(after))
        assert all(
            urlsplit(page.links[label]["href"]).path == "/profile"
            for label in PRESET_LABELS
        )
        assert page.links["All Time"]["href"] == "/profile"

    @pytest.mark.parametrize("label", DATED_PRESETS)
    def test_preset_filters_all_sections_to_its_window(
        self, client, new_user_id, label
    ):
        href = get_page(client).links[label]["href"]
        query = parse_qs(urlsplit(href).query)
        start = date.fromisoformat(query["date_from"][0])
        end = date.fromisoformat(query["date_to"][0])
        one_day = timedelta(days=1)
        add_expenses(
            new_user_id,
            [
                (10.0, "Food", start.isoformat(), "window-start"),
                (20.0, "Bills", end.isoformat(), "window-end"),
                (400.0, "Health", (start - one_day).isoformat(), "too-early"),
                (800.0, "Shopping", (end + one_day).isoformat(), "too-late"),
            ],
        )

        page = get_page(client, href)

        assert page.stats() == ("₹30.00", "2", "Bills")
        assert page.descriptions() == ["window-end", "window-start"]
        assert page.breakdown() == [("Bills", "₹20.00", 67), ("Food", "₹10.00", 33)]
        assert page.active_presets() == [label]
        assert not page.custom_range_is_active()
        assert page.range_values() == (start.isoformat(), end.isoformat())

    def test_all_time_link_removes_the_active_filter(self, client, user_id):
        filtered = get_page(client, **RANGE)

        page = get_page(client, filtered.links["All Time"]["href"])

        assert_unfiltered(page)
