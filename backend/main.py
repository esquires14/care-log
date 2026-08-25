"""
Care Log API — tracks daily notes, meds, vitals, and questions for
doctors, with optional photo attachments per entry.

Run with:
    uvicorn main:app --reload

Then open http://127.0.0.1:8000/docs for the interactive API explorer.

Auth: every /entries route requires a header  X-API-Key: <token>
The token defaults to "changeme" — set your own via the CARE_LOG_TOKEN
environment variable before starting the server:

    export CARE_LOG_TOKEN="something-only-you-know"
    uvicorn main:app --reload
"""

import os
import uuid
from datetime import datetime, date
from typing import Optional, List
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header, UploadFile, File, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

DB_PATH = os.environ.get("CARE_LOG_DB", "care_log.db")
UPLOAD_DIR = Path(__file__).parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
API_TOKEN = os.environ.get("CARE_LOG_TOKEN", "changeme")
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB

# ---------------------------------------------------------------------------
# Database setup
# ---------------------------------------------------------------------------

def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                category TEXT NOT NULL,
                note TEXT NOT NULL,
                image_path TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Auth — a single shared token, checked on every entries route.
# Simple by design: this app is meant for one person/family, not a
# multi-user system. Good enough to keep it off the open internet.
# ---------------------------------------------------------------------------

def require_token(x_api_key: Optional[str] = Header(default=None)):
    if x_api_key != API_TOKEN:
        raise HTTPException(status_code=401, detail="Missing or incorrect API key")
    return True


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class EntryCreate(BaseModel):
    entry_date: date = Field(..., description="Date the entry is for")
    category: str = Field(..., description="e.g. 'med', 'vital', 'note', 'question'")
    note: str = Field(..., min_length=1)


class EntryUpdate(BaseModel):
    entry_date: Optional[date] = None
    category: Optional[str] = None
    note: Optional[str] = None


class Entry(BaseModel):
    id: int
    entry_date: date
    category: str
    note: str
    image_path: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(title="Care Log API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


@app.on_event("startup")
def on_startup():
    init_db()


def row_to_entry(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "entry_date": row["entry_date"],
        "category": row["category"],
        "note": row["note"],
        "image_path": row["image_path"],
        "created_at": row["created_at"],
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/entries", response_model=List[Entry])
def list_entries(
    category: Optional[str] = None,
    entry_date: Optional[date] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    q: Optional[str] = None,
    _auth: bool = Depends(require_token),
):
    """List entries. Filter by category, an exact date, a date range
    (date_from/date_to), and/or a search term (q) matched against notes."""
    query = "SELECT * FROM entries WHERE 1=1"
    params: list = []
    if category:
        query += " AND category = ?"
        params.append(category)
    if entry_date:
        query += " AND entry_date = ?"
        params.append(entry_date.isoformat())
    if date_from:
        query += " AND entry_date >= ?"
        params.append(date_from.isoformat())
    if date_to:
        query += " AND entry_date <= ?"
        params.append(date_to.isoformat())
    if q:
        query += " AND note LIKE ?"
        params.append(f"%{q}%")
    query += " ORDER BY entry_date DESC, created_at DESC"

    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
    return [row_to_entry(r) for r in rows]


@app.post("/entries", response_model=Entry, status_code=201)
def create_entry(entry: EntryCreate, _auth: bool = Depends(require_token)):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO entries (entry_date, category, note, created_at) VALUES (?, ?, ?, ?)",
            (
                entry.entry_date.isoformat(),
                entry.category,
                entry.note,
                datetime.utcnow().isoformat(),
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM entries WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    return row_to_entry(row)


@app.get("/entries/{entry_id}", response_model=Entry)
def get_entry(entry_id: int, _auth: bool = Depends(require_token)):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return row_to_entry(row)


@app.put("/entries/{entry_id}", response_model=Entry)
def update_entry(entry_id: int, entry: EntryUpdate, _auth: bool = Depends(require_token)):
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Entry not found")

        updated = {
            "entry_date": entry.entry_date.isoformat() if entry.entry_date else existing["entry_date"],
            "category": entry.category or existing["category"],
            "note": entry.note or existing["note"],
        }
        conn.execute(
            "UPDATE entries SET entry_date = ?, category = ?, note = ? WHERE id = ?",
            (updated["entry_date"], updated["category"], updated["note"], entry_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    return row_to_entry(row)


@app.delete("/entries/{entry_id}", status_code=204)
def delete_entry(entry_id: int, _auth: bool = Depends(require_token)):
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Entry not found")
        if existing["image_path"]:
            _delete_image_file(existing["image_path"])
        conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        conn.commit()
    return None


@app.post("/entries/{entry_id}/image", response_model=Entry)
async def upload_image(
    entry_id: int, file: UploadFile = File(...), _auth: bool = Depends(require_token)
):
    """Attach a photo to an entry (replaces any existing photo on it)."""
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported image type '{file.content_type}'. Use JPEG, PNG, WEBP, or GIF.",
        )

    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Entry not found")

        contents = await file.read()
        if len(contents) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=400, detail="Image is larger than 8 MB")

        if existing["image_path"]:
            _delete_image_file(existing["image_path"])

        ext = Path(file.filename or "").suffix or ".jpg"
        filename = f"{uuid.uuid4().hex}{ext}"
        (UPLOAD_DIR / filename).write_bytes(contents)

        conn.execute(
            "UPDATE entries SET image_path = ? WHERE id = ?", (filename, entry_id)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    return row_to_entry(row)


@app.delete("/entries/{entry_id}/image", response_model=Entry)
def delete_image(entry_id: int, _auth: bool = Depends(require_token)):
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Entry not found")
        if existing["image_path"]:
            _delete_image_file(existing["image_path"])
        conn.execute("UPDATE entries SET image_path = NULL WHERE id = ?", (entry_id,))
        conn.commit()
        row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    return row_to_entry(row)


def _delete_image_file(filename: str):
    path = UPLOAD_DIR / filename
    if path.exists():
        path.unlink()


@app.get("/")
def root():
    return {"status": "ok", "message": "Care Log API is running. Visit /docs for the API explorer."}
