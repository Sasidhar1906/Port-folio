# Portfolio — Gedela Sasidhar Chakrapani

A personal portfolio styled as an engineering datasheet, with an optional FastAPI backend.

```
index.html            the page
assets/styles.css     design system, light + dark themes, responsive layout
assets/app.js         oscilloscope, theme toggle, scroll reveals, live stats, contact form
backend/app/main.py   FastAPI: contact form storage, live stats, serves the site
backend/tests/        API tests
```

## Run it locally (site + backend, one command)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. API docs are at `/api/docs`. Run the tests with `pytest`.

## What the backend does

| Endpoint | Purpose |
| --- | --- |
| `POST /api/contact` | Validates a message and stores it in SQLite. Honeypot field and a per-IP rate limit (5 per hour) keep spam out. |
| `GET /api/messages` | Your inbox. Only enabled when `ADMIN_TOKEN` is set; send it as the `X-Admin-Token` header. |
| `GET /api/stats` | Codeforces (max) and LeetCode ratings, cached for 30 minutes. |
| `GET /api/health` | Health check. |

Settings are environment variables — see `backend/.env.example`.

## The site works without the backend

The page is plain static files, so it can be hosted anywhere (GitHub Pages, Netlify, Vercel…) without the backend. In that mode:

- the ratings shown are the ones written in `index.html`;
- the contact form opens the visitor's mail app with the message filled in.

To connect a statically hosted site to a hosted backend (Render, Railway, Fly.io, a VPS…):

1. Deploy `backend/` and start it with `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
2. Set `ALLOWED_ORIGINS` on the backend to your site's URL and choose an `ADMIN_TOKEN`.
3. In `index.html`, set `<meta name="api-base" content="https://your-backend-url">`.

Note: the rate limiter is in memory and keyed on the connecting IP. Behind a reverse proxy, run uvicorn with `--proxy-headers` so it sees the visitor's address.

## Editing content

All text lives in `index.html`. Elements marked `data-live="..."` are overwritten by `/api/stats` when the backend is reachable.
