# Spec: Login and Logout

## Overview
Let registered users sign in and out. `GET /login` already renders the sign-in form, but
submitting it returns 405, and `/logout` is a placeholder string. This step checks the
submitted email and password against the `users` table, remembers the signed-in user in
Flask's session, and clears that session on logout. The navigation bar and landing page
change to match whether someone is signed in. It follows registration (Step 2), which
creates the accounts, and comes before the profile page (Step 4) and the expense pages
(Steps 7 to 9), which all need to know who the current user is.

## Depends on
- Step 1: Database setup (`users` table, `get_db()`)
- Step 2: Registration (`create_user()`, lowercase emails, `app.secret_key`, the success
  message on `/login`)

## Routes
- `POST /login` — check the credentials and start a session — public
- `GET /logout` — clear the session and redirect to `/login` — public; replaces the
  existing stub and is harmless when nobody is signed in

The existing `GET /login` and `GET`/`POST /register` stay public, but redirect to `/`
when the user is already signed in.

Responses for `POST /login`:

| Case | Response |
| --- | --- |
| Success | 302 redirect to `/` |
| Email or password is blank | 400, re-render with `Please enter your email and password.` |
| Unknown email or wrong password | 401, re-render with `Incorrect email or password.` |

Unknown email and wrong password must give the same message and status.

After sign-in, users go to `/` because `/profile` is still a stub until Step 4.

`GET /logout` redirects to `/login` with the flashed message `You have been signed out.`

## Database changes
No database changes. The `users` table in `database/db.py` already has everything needed.

One new helper is needed in `database/db.py`, as no lookup exists yet:
- `get_user_by_email(email)` — returns the matching user row, or `None`

## Templates
- **Create:** none
- **Modify:**
  - `templates/login.html` — use `url_for('login')` for the form action (it is currently
    hardcoded), and refill the email after an error, never the password
  - `templates/base.html` — when signed in, show the user's name and a "Sign out" link in
    place of "Sign in" and "Get started"
  - `templates/landing.html` — when signed in, hide the "Start tracking free", "Sign in"
    and "Create free account" calls to action

## Files to change
- `app.py` — handle POST on `/login`, implement `/logout`, redirect signed-in users away
  from `/login` and `/register`
- `database/db.py` — add `get_user_by_email()`
- `templates/login.html`, `templates/base.html`, `templates/landing.html` — as above
- `static/css/style.css` — style the user's name in the nav, and keep "Sign out" visible on
  phones (the 600px media query hides every nav link without `.nav-cta`)
- `tests/test_registration.py` — use the shared fixture from `tests/conftest.py`
- `CLAUDE.md` — add `POST /login`, mark `GET /logout` as implemented, and add
  `get_user_by_email()` where the `db.py` helpers are listed

## Files to create
- `tests/conftest.py` — the temporary-database setup and `client` fixture, moved from
  `tests/test_registration.py` so every test file is isolated from `expense_tracker.db`
- `tests/test_login_logout.py` — tests for this step

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify them with `check_password_hash`
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Use `url_for()` for every internal link, form action and redirect
- Keep SQL in `database/db.py`, and close every connection, including on errors
- Trim and lowercase the email before the lookup, to match registration. Never trim or
  alter the password
- Do not apply the 8-character minimum at login; the demo password `demo123` has 7
- Store only `user_id` and `user_name` in the session, never the password or its hash.
  Flask's session cookie is signed, not encrypted
- Call `session.clear()` before setting the session values at login. At logout, call it
  before `flash()`, because flashed messages are stored in the session
- Do not accept a `next` redirect parameter in this step
- Keep the success message on `/login` working for new registrations
- Leave `/profile` and the expense routes as stubs, with no access checks yet

## Definition of done
- [ ] The app starts without errors and `GET /login` shows the form when signed out
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/`, and the nav shows
      "Demo User" and "Sign out" instead of "Sign in" and "Get started"
- [ ] Signing in as `  DEMO@Spendly.com  ` also works (send it with curl)
- [ ] A newly registered account can sign in with its password
- [ ] A wrong password and an unknown email show the same message, both with status 401
- [ ] A blank email or password shows the "Please enter" message with status 400 (send it
      with curl)
- [ ] After an error, the email is still filled in and the password is empty
- [ ] The user stays signed in after refreshing and moving between pages
- [ ] While signed in, `/login` and `/register` redirect to `/`
- [ ] While signed in, the landing page shows no sign-in or create-account buttons
- [ ] "Sign out" redirects to `/login` with "You have been signed out.", shown only once,
      and the nav returns to "Sign in" and "Get started"
- [ ] Opening `/logout` when signed out does not cause an error
- [ ] "Sign out" is visible and usable at a 375px wide screen
- [ ] A user named `<script>alert(1)</script>` sees that text in the nav; it does not run
- [ ] `pytest` passes, including the registration tests, and leaves `expense_tracker.db`
      unchanged
