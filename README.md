# ConstructMind

A local-first construction design decision-support application. The demo includes persistent project and model controls, multiple levels and rectangular rooms, editable perimeter walls, doors and windows, flat and gable roofs, a 3D room viewer with exterior/interior modes and generated furnishings, safe change preview/apply/undo, a local rules-based building brief generator, local document review, editable BOQ, schedule and procurement inputs, change history, independent checks, and downloadable PDF project reports. Building generation and model arithmetic run locally; optional voice transcription is restricted to browsers that guarantee on-device recognition.

## Requirements

- Python 3.11+ (the current environment also runs the checks on Python 3.14)
- Node.js 20+

## Run locally (no cloud services required)

After the one-time setup below, run `./start-local.command` from the project folder in Terminal. It starts the API, waits for its database migrations and health check, starts the frontend, and opens the demo. Keep the Terminal window open while presenting; press Control-C there to stop services started by the launcher. The launcher reports startup errors instead of opening a page before the API is ready.

If dependencies have not been installed yet, use the commands below once. They install packages from the configured package registries; normal demo use afterward is local and does not require an online AI or cloud service.

In the first terminal:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API applies Alembic migrations on startup and seeds a demo project when the database is empty. By default, SQLite data is stored in `backend/constructmind.db`. Set `CONSTRUCTMIND_DATABASE_URL` to use another SQLAlchemy database URL.

In a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5178. The initial Living Room is 5 m × 4 m (20 m²); changing width to 7 m produces 35 m², a 15 m² increase. The Vite development server proxies API requests to the local FastAPI service.

## API overview

- `GET /health`
- `GET /api/projects`, `POST /api/projects`
- `GET /api/projects/{id}`, `PATCH /api/projects/{id}`, `DELETE /api/projects/{id}`
- `GET /api/projects/{id}/model`, `PUT /api/projects/{id}/model`
- `POST /api/projects/{id}/building-brief` drafts a multi-floor, furnished model from a brief that includes width and length in metres.
- `POST /api/projects/{id}/changes/preview`; confirm with `POST /api/projects/{id}/changes/{change_id}/apply`
- `GET /api/projects/{id}/changes`, `POST /api/projects/{id}/changes/{change_id}/undo`
- `POST /api/projects/{id}/schedule/tasks`, `POST /api/projects/{id}/procurement`
- `GET /api/projects/{id}/verification`, `POST /api/projects/{id}/reports`
- `GET/POST /api/projects/{id}/boq`, `PATCH/DELETE /api/projects/{id}/boq/{item_id}`
- `GET /api/project` returns the demo project in the shape consumed by the UI.
- `POST /api/projects/{id}/requests/parse` interprets supported typed requests; `GET/POST /api/projects/{id}/conversation` stores a project-scoped conversation.
- `GET/POST /api/projects/{id}/documents` stores and reviews local PDF, CSV, and XLSX uploads.
- `GET /api/projects/{id}/reports`, `GET /api/projects/{id}/reports/{report_id}` read saved report history and details.
- `GET /api/projects/{id}/reports/{report_id}/download` downloads the saved report as a readable PDF.

Model values currently support metric units. Dimensions and level heights must be positive within explicit bounds. Replacing a model increments its version. Area is derived and is not stored as an independent value.

## Checks

```sh
./scripts/check.sh
npm_config_cache=./work/npm-cache npm audit --prefix frontend
```

## Current scope and limitations

The brief builder uses a local rules-based layout template; it requires explicit building width and length, then drafts floors, rooms, envelope openings, and starter furniture for review. Speech recognition uses the browser's on-device mode only; a compatible browser and installed local language pack are required. If unavailable, the same brief can be typed. A generated model is a visualization draft, not a construction-ready drawing. Actual payments/invoices, supplier quotations, structural/code review, and critical-path scheduling are not tracked.
