import sqlite3
from datetime import date, datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent.parent / "expense_tracker.db"


def get_db():
    """Return a SQLite connection with dict-like rows and foreign keys enforced."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables. Safe to call multiple times."""
    conn = get_db()
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    amount REAL NOT NULL,
                    category TEXT NOT NULL,
                    date TEXT NOT NULL,
                    description TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (user_id) REFERENCES users (id)
                )
                """
            )
    finally:
        conn.close()


def create_user(name, email, password):
    """Insert a user with a hashed password and return the new id.

    Raises sqlite3.IntegrityError if the email is already registered.
    """
    conn = get_db()
    try:
        with conn:
            return conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password)),
            ).lastrowid
    finally:
        conn.close()


def get_user_by_email(email):
    """Return the user row with this exact email, or None if there isn't one."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return a dict of the user's profile details, or None if there is no such user."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": f"{datetime.fromisoformat(row['created_at']):%B %Y}",
    }


def get_summary_stats(user_id):
    """Return the user's total spent, transaction count and top category as a dict.

    Ties for top category go to the alphabetically first name.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, ROUND(SUM(amount), 2) AS total, COUNT(*) AS num_expenses "
            "FROM expenses WHERE user_id = ? "
            "GROUP BY category ORDER BY total DESC, category ASC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {"total_spent": 0, "transaction_count": 0, "top_category": "—"}
    return {
        "total_spent": round(sum(row["total"] for row in rows), 2),
        "transaction_count": sum(row["num_expenses"] for row in rows),
        "top_category": rows[0]["category"],
    }


def get_recent_transactions(user_id, limit=10):
    """Return the user's latest expenses as dicts, newest first.

    Dates are formatted for display, e.g. "8 Nov 2026".
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT date, description, category, amount FROM expenses "
            "WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    finally:
        conn.close()

    transactions = []
    for row in rows:
        day = date.fromisoformat(row["date"])
        transactions.append(
            {
                # Not %-d, which strftime doesn't support on Windows.
                "date": f"{day.day} {day:%b %Y}",
                "description": row["description"] or "",
                "category": row["category"],
                "amount": row["amount"],
            }
        )
    return transactions


def get_category_breakdown(user_id):
    """Return the user's spending per category as dicts, largest amount first.

    Each dict has name, amount and pct. The integer pcts sum to 100, with the
    largest category absorbing any rounding remainder.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, ROUND(SUM(amount), 2) AS total FROM expenses "
            "WHERE user_id = ? GROUP BY category ORDER BY total DESC, category ASC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    grand_total = sum(row["total"] for row in rows)
    if grand_total <= 0:
        return [{"name": row["category"], "amount": row["total"], "pct": 0} for row in rows]

    breakdown = [
        {
            "name": row["category"],
            "amount": row["total"],
            "pct": round(row["total"] * 100 / grand_total),
        }
        for row in rows
    ]
    breakdown[0]["pct"] += 100 - sum(item["pct"] for item in breakdown)
    return breakdown


def seed_db():
    """Insert a demo user and sample expenses, unless any user already exists."""
    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return

        # (day of current month, amount, category, description)
        samples = [
            (1, 1200.00, "Bills", "Electricity bill"),
            (4, 350.50, "Food", "Groceries"),
            (8, 120.00, "Transport", "Metro card top-up"),
            (12, 499.00, "Entertainment", "Movie tickets"),
            (16, 650.00, "Health", "Pharmacy"),
            (20, 1899.00, "Shopping", "Running shoes"),
            (24, 275.75, "Food", "Dinner with friends"),
            (28, 200.00, "Other", "Birthday card and gift wrap"),
        ]
        today = date.today()

        # One transaction: a failure leaves no partial seed data behind.
        with conn:
            user_id = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
            ).lastrowid
            conn.executemany(
                "INSERT INTO expenses (user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (user_id, amount, category, today.replace(day=day).isoformat(), description)
                    for day, amount, category, description in samples
                ],
            )
    finally:
        conn.close()
