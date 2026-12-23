import os
import re
import sqlite3

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db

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

    # Hardcoded until Step 5 replaces it with the signed-in user's real data.
    user = {
        "name": "Demo User",
        "initials": "DU",
        "email": "demo@spendly.com",
        "member_since": "November 2026",
    }
    stats = {"total_spent": 5194.25, "transaction_count": 8, "top_category": "Shopping"}
    transactions = [
        {"date": "28 Nov 2026", "description": "Birthday card and gift wrap", "category": "Other", "amount": 200.00},
        {"date": "24 Nov 2026", "description": "Dinner with friends", "category": "Food", "amount": 275.75},
        {"date": "20 Nov 2026", "description": "Running shoes", "category": "Shopping", "amount": 1899.00},
        {"date": "16 Nov 2026", "description": "Pharmacy", "category": "Health", "amount": 650.00},
        {"date": "12 Nov 2026", "description": "Movie tickets", "category": "Entertainment", "amount": 499.00},
        {"date": "8 Nov 2026", "description": "Metro card top-up", "category": "Transport", "amount": 120.00},
        {"date": "4 Nov 2026", "description": "Groceries", "category": "Food", "amount": 350.50},
        {"date": "1 Nov 2026", "description": "Electricity bill", "category": "Bills", "amount": 1200.00},
    ]
    categories = [
        {"name": "Shopping", "total": 1899.00},
        {"name": "Bills", "total": 1200.00},
        {"name": "Health", "total": 650.00},
        {"name": "Food", "total": 626.25},
        {"name": "Entertainment", "total": 499.00},
        {"name": "Other", "total": 200.00},
        {"name": "Transport", "total": 120.00},
    ]
    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
        categories=categories,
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
