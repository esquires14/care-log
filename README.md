# Care Log

A small full-stack app for tracking daily notes, meds, vitals, and questions
for doctors — with photo attachments, search, and a simple login. Built as
a learning project. Backend is FastAPI + SQLite, frontend is plain HTML/JS
(no build step, nothing to install beyond Python).

## Running it

**1. Backend**

```bash
cd backend
python3 -m venv venv
source venv/bin/activate      # on Windows: venv\Scripts\activate
pip install -r requirements.txt

# Set your own access key (defaults to "changeme" if you skip this)
export CARE_LOG_TOKEN="something-only-you-know"

uvicorn main:app --reload
```

This starts the API at `http://127.0.0.1:8000`. Visit
`http://127.0.0.1:8000/docs` for the interactive API explorer — every
endpoint (including image upload) can be tried straight from the browser.

**2. Frontend**

Open `frontend/index.html` directly in your browser (double-click it, or
`open frontend/index.html` / `start frontend/index.html`). No server
needed — it's a single static file.

The first time you open it, it'll ask for your key — enter whatever you
set as `CARE_LOG_TOKEN` (or `changeme` if you didn't set one). It's
remembered in your browser after that.

If your API isn't at `127.0.0.1:8000`, edit the `API_BASE` constant near
the top of the `<script>` tag in `index.html`.

**3. Tests**

```bash
cd backend
pytest
```

Tests use a throwaway `test_care_log.db` file, so they never touch your
real entries.

## What's built

- Full CRUD on entries: create, list, view, **edit in place**, delete
- **Photo attachments** — attach a photo when creating an entry, or add/
  replace/remove one later via Edit. Click any photo to view it full-size.
- **Filters**: category, a date range (from/to), and a live text search
  across notes
- **Validation errors surfaced in the UI** — if the API rejects a request
  (bad data, wrong key, missing entry), the actual reason shows up in the
  form instead of a generic failure
- **Simple auth** — every API route requires an `X-API-Key` header,
  checked against `CARE_LOG_TOKEN`. Good enough to keep this off the open
  internet; not meant for multi-user use
- **Tests** — a pytest suite covering auth, CRUD, filters, search, and
  image upload/removal

## Suggested next steps, if you want to keep building

1. **Multiple photos per entry** — right now it's one photo per entry;
   try modeling a separate `photos` table with a foreign key to `entries`.
2. **Full-text search** — swap the `LIKE` search for SQLite's FTS5
   extension for faster, smarter matching.
3. **Per-user accounts** — replace the single shared token with real
   user accounts and hashed passwords (`passlib`), if more than one
   person needs their own login.
4. **Deploy it** — Render, Railway, or Fly.io all have free tiers that
   work for a small FastAPI + SQLite app. You'll need a persistent disk
   for both `care_log.db` and the `uploads/` folder.
5. **Rebuild the frontend in React** — you've now built the same features
   twice by hand (vanilla JS DOM updates); doing it a third time in React
   is when you'll really feel why its state model exists.

## Why this stack

- **FastAPI** auto-generates interactive docs and validates requests via
  Pydantic models, so you get immediate feedback on what your API is
  doing without writing any extra code.
- **SQLite** is a single file, zero setup — no database server to install
  or manage.
- **Vanilla JS frontend** avoids npm/build tooling entirely so you can
  open a file and start editing immediately.
