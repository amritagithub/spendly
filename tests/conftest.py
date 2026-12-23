import tempfile
from pathlib import Path

import pytest

from database import db

# app.py creates and seeds the database on import, so redirect it to a temporary
# file first. This keeps the real expense_tracker.db untouched.
_import_dir = tempfile.TemporaryDirectory()
db.DB_PATH = Path(_import_dir.name) / "import.db"

from app import app  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setitem(app.config, "TESTING", True)
    db.init_db()
    db.seed_db()
    return app.test_client()
