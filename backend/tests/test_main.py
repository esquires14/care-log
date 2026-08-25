"""
Tests for the Care Log API.

Run from the backend/ directory with:
    pytest

These use FastAPI's TestClient (built on httpx), which calls the app
in-process — no server needs to be running.
"""

import os
import sys
from pathlib import Path

# Make sure "import main" finds backend/main.py regardless of where
# pytest is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

# Use a throwaway database file for tests so we never touch real data.
os.environ["CARE_LOG_DB"] = "test_care_log.db"
os.environ["CARE_LOG_TOKEN"] = "test-token"

from fastapi.testclient import TestClient
import main

client = TestClient(main.app)
HEADERS = {"X-API-Key": "test-token"}


@pytest.fixture(autouse=True)
def clean_db():
    """Wipe the entries table before every test so tests don't leak state."""
    with main.get_db() as conn:
        conn.execute("DELETE FROM entries")
        conn.commit()
    yield


def test_requires_auth():
    res = client.get("/entries")
    assert res.status_code == 401


def test_rejects_wrong_token():
    res = client.get("/entries", headers={"X-API-Key": "wrong"})
    assert res.status_code == 401


def test_create_and_list_entry():
    res = client.post(
        "/entries",
        json={"entry_date": "2026-08-25", "category": "note", "note": "Good morning, stable overnight."},
        headers=HEADERS,
    )
    assert res.status_code == 201
    body = res.json()
    assert body["category"] == "note"
    assert body["note"] == "Good morning, stable overnight."

    res = client.get("/entries", headers=HEADERS)
    assert res.status_code == 200
    assert len(res.json()) == 1


def test_create_rejects_empty_note():
    res = client.post(
        "/entries",
        json={"entry_date": "2026-08-25", "category": "note", "note": ""},
        headers=HEADERS,
    )
    assert res.status_code == 422  # validation error, empty note not allowed


def test_get_single_entry_not_found():
    res = client.get("/entries/9999", headers=HEADERS)
    assert res.status_code == 404


def test_update_entry():
    create = client.post(
        "/entries",
        json={"entry_date": "2026-08-25", "category": "vital", "note": "HR 132"},
        headers=HEADERS,
    )
    entry_id = create.json()["id"]

    res = client.put(
        f"/entries/{entry_id}",
        json={"note": "HR 128, trending down"},
        headers=HEADERS,
    )
    assert res.status_code == 200
    assert res.json()["note"] == "HR 128, trending down"
    assert res.json()["category"] == "vital"  # untouched fields stay the same


def test_delete_entry():
    create = client.post(
        "/entries",
        json={"entry_date": "2026-08-25", "category": "note", "note": "temp"},
        headers=HEADERS,
    )
    entry_id = create.json()["id"]

    res = client.delete(f"/entries/{entry_id}", headers=HEADERS)
    assert res.status_code == 204

    res = client.get(f"/entries/{entry_id}", headers=HEADERS)
    assert res.status_code == 404


def test_filter_by_category():
    client.post("/entries", json={"entry_date": "2026-08-25", "category": "med", "note": "Lasix 2mg"}, headers=HEADERS)
    client.post("/entries", json={"entry_date": "2026-08-25", "category": "note", "note": "Slept well"}, headers=HEADERS)

    res = client.get("/entries?category=med", headers=HEADERS)
    results = res.json()
    assert len(results) == 1
    assert results[0]["category"] == "med"


def test_filter_by_date_range():
    client.post("/entries", json={"entry_date": "2026-08-01", "category": "note", "note": "early"}, headers=HEADERS)
    client.post("/entries", json={"entry_date": "2026-08-20", "category": "note", "note": "mid"}, headers=HEADERS)
    client.post("/entries", json={"entry_date": "2026-08-30", "category": "note", "note": "late"}, headers=HEADERS)

    res = client.get("/entries?date_from=2026-08-10&date_to=2026-08-25", headers=HEADERS)
    results = res.json()
    assert len(results) == 1
    assert results[0]["note"] == "mid"


def test_search_notes():
    client.post("/entries", json={"entry_date": "2026-08-25", "category": "question", "note": "Ask about extubation timeline"}, headers=HEADERS)
    client.post("/entries", json={"entry_date": "2026-08-25", "category": "note", "note": "Nurse shift change at 7pm"}, headers=HEADERS)

    res = client.get("/entries?q=extubation", headers=HEADERS)
    results = res.json()
    assert len(results) == 1
    assert "extubation" in results[0]["note"]


def test_image_upload_rejects_bad_type():
    create = client.post(
        "/entries",
        json={"entry_date": "2026-08-25", "category": "note", "note": "photo test"},
        headers=HEADERS,
    )
    entry_id = create.json()["id"]

    res = client.post(
        f"/entries/{entry_id}/image",
        headers=HEADERS,
        files={"file": ("note.txt", b"not an image", "text/plain")},
    )
    assert res.status_code == 400


def test_image_upload_and_delete():
    create = client.post(
        "/entries",
        json={"entry_date": "2026-08-25", "category": "note", "note": "photo test"},
        headers=HEADERS,
    )
    entry_id = create.json()["id"]

    # A minimal valid 1x1 PNG, just enough to pass the content-type check.
    png_bytes = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
        "53de0000000c4944415478da6360000002000155a1f9600000000049454e44"
        "ae426082"
    )
    res = client.post(
        f"/entries/{entry_id}/image",
        headers=HEADERS,
        files={"file": ("test.png", png_bytes, "image/png")},
    )
    assert res.status_code == 200
    assert res.json()["image_path"] is not None

    res = client.delete(f"/entries/{entry_id}/image", headers=HEADERS)
    assert res.status_code == 200
    assert res.json()["image_path"] is None
