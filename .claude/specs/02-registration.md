# Spec: Registration

## Overview
Make the existing "Create your account" form work. `GET /register` already renders
`register.html`, but the form posts to `/register`, which does not accept POST yet and
returns 405. This step validates the submitted name, email and password, stores a new
user with a hashed password, and redirects to the sign-in page with a success message.
It follows database setup because it is the first feature to write user data, and it
comes before login and logout (Step 3) because those need real accounts to
authenticate against. Registering does not sign the user in; sessions belong to Step 3.

## Depends on
- Step 1: Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `POST /register` — validate the form, create the user, redirect to `/login` — public

The existing `GET /register` stays public and keeps rendering the empty form. Both
methods are handled by the existing `register()` view.

Responses for `POST /register`:

| Case | Response |
| --- | --- |
| Success | 302 redirect to `/login`, with a flashed success message |
| Validation failure | 400, re-render `register.html` with `error` |
| Email already registered | 409, re-render `register.html` with `error` |

Validation, checked in this order, showing the first failure only:

| Rule | Error message |
| --- | --- |
| Name is not blank after trimming | `Please enter your full name.` |
| Email is not blank and has the basic shape `x@y.z` with no spaces | `Please enter a valid email address.` |
| Password is at least 8 characters | `Password must be at least 8 characters.` |
| Email is not already in use | `An account with this email already exists.` |

## Database changes
No database changes. The `users` table in `database/db.py` already has `name`, `email`
(`UNIQUE NOT NULL`), `password_hash` and `created_at`.

One new helper is needed in `database/db.py`:
- `create_user(name, email, password)` — hashes the password, inserts the user and
  returns the new id. Lets `sqlite3.IntegrityError` propagate on a duplicate email.

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html` — refill `name` and `email` after an error (never the
    password), add `minlength="8"` to the password input, and use
    `url_for('register')` for the form action
  - `templates/login.html` — show flashed success messages above the form

## Files to change
- `app.py` — accept GET and POST on `/register`, add the form handling, set `app.secret_key`
- `database/db.py` — add `create_user()`
- `templates/register.html` — as described above
- `templates/login.html` — as described above
- `static/css/style.css` — add an `.auth-success` style alongside `.auth-error`

## Files to create
- `tests/test_registration.py` — tests for the success, validation and duplicate cases,
  run against a temporary database, never `expense_tracker.db`

## New dependencies
No new dependencies. `flask`, `werkzeug`, `pytest` and `pytest-flask` are already in
`requirements.txt`.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Validate on the server; HTML attributes such as `required` are only a convenience
- Trim the name and email, and lowercase the email before storing it, because the
  `UNIQUE` constraint is case-sensitive. Never trim or alter the password
- Detect duplicates by catching `sqlite3.IntegrityError` from the insert, not only by
  checking first, so simultaneous requests cannot cause a 500
- Close every database connection, including when an error occurs
- Never log, flash or re-render the password
- Read the secret key from the `SECRET_KEY` environment variable, with a clearly
  labelled development-only fallback
- Do not implement `POST /login`, sessions or logout; they belong to Step 3

## Definition of done
- [ ] The app starts without errors and `GET /register` shows the empty form
- [ ] Submitting valid details redirects to `/login` and shows a success message
- [ ] Refreshing `/login` afterwards no longer shows the message
- [ ] The new row in `users` has the right name, a lowercase email and a hashed password
- [ ] A blank or whitespace-only name shows the name error and creates no user
- [ ] An invalid email shows the email error and creates no user (send the request
      without browser validation, for example with curl)
- [ ] A 7-character password shows the password error; an 8-character one is accepted
- [ ] Registering `demo@spendly.com` shows the duplicate error, not a 500
- [ ] Registering `DEMO@Spendly.com` also shows the duplicate error
- [ ] After any error, name and email are still filled in and the password is empty
- [ ] A name such as `<script>alert(1)</script>` is shown as text and does not run
- [ ] `pytest` passes and leaves `expense_tracker.db` unchanged
