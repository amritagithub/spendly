import calendar
import os
import re
import sqlite3
from datetime import date, datetime

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

app = Flask(__name__)
# Development-only fallback: set SECRET_KEY in the environment for real deployments.
app.secret_key = os.environ.get("SECRET_KEY") or "dev-only-insecure-key"

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MIN_PASSWORD_LENGTH = 8

with app.app_context():
    init_db()
    seed_db()


def validate_registration(name, email, password):
    """Return the first validation error message, or None if all fields are valid."""
    if not name:
        return "Please enter your full name."
    if not EMAIL_PATTERN.fullmatch(email):
        return "Please enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    return None


def get_initials(name):
    """Return the uppercase initials of the first and last words of a name."""
    words = name.split()
    return "".join(word[0] for word in (words[:1] + words[1:][-1:])).upper()


def parse_iso_date(value):
    """Return value as a YYYY-MM-DD string, or None if it is missing or malformed."""
    try:
        # isoformat() pads values like 2026-3-5, which would compare wrongly as text.
        return datetime.strptime(value or "", "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def months_before(day, months):
    """Return the same day a number of months earlier, clamped to that month's last day."""
    year, month_index = divmod(day.year * 12 + day.month - 1 - months, 12)
    month = month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def get_date_presets(today):
    """Return the quick-select date ranges as dicts with label, date_from and date_to."""
    last_day = calendar.monthrange(today.year, today.month)[1]
    ranges = [
        ("This Month", today.replace(day=1), today.replace(day=last_day)),
        ("Last 3 Months", months_before(today, 3), today),
        ("Last 6 Months", months_before(today, 6), today),
    ]
    presets = [
        {"label": label, "date_from": start.isoformat(), "date_to": end.isoformat()}
        for label, start, end in ranges
    ]
    presets.append({"label": "All Time", "date_from": None, "date_to": None})
    return presets


def get_active_preset(presets, date_from, date_to):
    """Return the label of the preset matching the range, or None for a custom range."""
    for preset in presets:
        if (preset["date_from"], preset["date_to"]) == (date_from, date_to):
            return preset["label"]
    return None


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("landing"))
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    # The UNIQUE constraint is case-sensitive, so store emails in lowercase.
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = validate_registration(name, email, password)
    if error:
        return render_template("register.html", error=error, name=name, email=email), 400

    try:
        create_user(name, email, password)
    except sqlite3.IntegrityError:
        error = "An account with this email already exists."
        return render_template("register.html", error=error, name=name, email=email), 409

    flash("Account created. Please sign in.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("landing"))
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        error = "Please enter your email and password."
        return render_template("login.html", error=error, email=email), 400

    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        # Same message for both cases, so it doesn't reveal which emails exist.
        error = "Incorrect email or password."
        return render_template("login.html", error=error, email=email), 401

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    # Clear before flashing: flashed messages are stored in the session.
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]
    user = get_user_by_id(user_id)
    if user is None:
        # The account no longer exists, so the session is stale.
        session.clear()
        return redirect(url_for("login"))

    date_from = parse_iso_date(request.args.get("date_from"))
    date_to = parse_iso_date(request.args.get("date_to"))
    if date_from and date_to and date_from > date_to:
        flash("Start date must be before end date.", "error")
        date_from = date_to = None
    elif not (date_from and date_to):
        # Half a range means no filter.
        date_from = date_to = None
    presets = get_date_presets(date.today())

    return render_template(
        "profile.html",
        user=user,
        initials=get_initials(user["name"]),
        stats=get_summary_stats(user_id, date_from=date_from, date_to=date_to),
        transactions=get_recent_transactions(user_id, date_from=date_from, date_to=date_to),
        categories=get_category_breakdown(user_id, date_from=date_from, date_to=date_to),
        presets=presets,
        active_preset=get_active_preset(presets, date_from, date_to),
        date_from=date_from,
        date_to=date_to,
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
