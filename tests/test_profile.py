import re
from pathlib import Path

import pytest

from database import db

TEMPLATE = Path(__file__).parent.parent / "templates" / "profile.html"


@pytest.fixture
def page(client):
    """The profile page as seen by the seeded demo user."""
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_signed_out_visitor_is_redirected_to_login(client):
    response = client.get("/profile")

    assert response.status_code == 302
    assert response.location == "/login"


def test_signing_out_protects_the_page_again(client, page):
    client.get("/logout")

    assert client.get("/profile").location == "/login"


def test_shows_user_info(page):
    assert '<h1 class="profile-name">Demo User</h1>' in page
    assert "demo@spendly.com" in page
    assert "Member since" in page


def test_shows_summary_stats(page):
    stats = re.findall(r'<dd class="profile-stat-value">(.*?)</dd>', page)

    assert stats == ["₹5,194.25", "8", "Shopping"]


def test_transactions_and_categories_agree_with_the_stats(page):
    table = page.split("<tbody>")[1].split("</tbody>")[0]
    breakdown = page.split('<ul class="profile-categories">')[1].split("</ul>")[0]

    def amounts(html):
        return [float(value.replace(",", "")) for value in re.findall(r"₹([\d,.]+)", html)]

    assert table.count("<tr>") == len(amounts(table)) == 8
    assert sum(amounts(table)) == pytest.approx(5194.25)
    assert len(amounts(breakdown)) == 7
    assert sum(amounts(breakdown)) == pytest.approx(5194.25)
    assert amounts(breakdown) == sorted(amounts(breakdown), reverse=True)


def test_every_category_badge_has_a_style(client, page):
    css = client.get("/static/css/profile.css").get_data(as_text=True)
    badges = set(re.findall(r"profile-badge-[\w-]+", page))

    assert len(badges) == 7
    for badge in badges:
        assert f".{badge} " in css


def test_navbar_shows_signed_in_state(client):
    db.create_user("Asha Rao", "asha@example.com", "s3cret-pass")
    client.post("/login", data={"email": "asha@example.com", "password": "s3cret-pass"})
    page = client.get("/profile").get_data(as_text=True)
    nav = page.split("<nav")[1].split("</nav>")[0]

    assert "Asha Rao" in nav
    assert 'href="/logout"' in nav


def test_no_hex_colours_or_inline_styles(client):
    template = TEMPLATE.read_text(encoding="utf-8")
    css = client.get("/static/css/profile.css").get_data(as_text=True)

    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", template + css)
    assert "style=" not in template
    assert "<style" not in template
