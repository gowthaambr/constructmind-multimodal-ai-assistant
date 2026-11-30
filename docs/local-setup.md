# Local setup

After the one-time dependency setup in the root README, start both local services together from the project root with `./start-local.command`. Run that command in Terminal and keep the window open during the demo. The launcher waits for the API health check and frontend proxy before opening the page. If macOS does not open a browser automatically, visit http://127.0.0.1:5177. To stop services started by the launcher, press Control-C in that Terminal window.

The API applies its Alembic migrations and seeds a demo model at startup. SQLite data is local in `backend/constructmind.db`. The frontend sends API requests through its local Vite proxy, so the demo does not rely on a hosted backend or remote AI service. Set `CONSTRUCTMIND_DATABASE_URL` before launching the API to select a different local database URL. Set `VITE_API_URL` only if you intentionally need a separate API origin.

Natural-language width changes and building briefs use deterministic local rules by default and do not require a model download. The brief builder requires width and length in metres and produces an editable draft of floors, rooms, walls, openings, roofs, and starter furniture. To try optional local model parsing, set `CONSTRUCTMIND_LLM_PROVIDER=ollama` and `CONSTRUCTMIND_OLLAMA_MODEL` to a model tag already installed in your local Ollama runtime. The app checks the local tags endpoint and falls back to deterministic parsing if the runtime or model is unavailable. It never downloads an Ollama model during startup.

Voice building is supported only where the browser provides on-device speech recognition. The app sets the browser's local-processing requirement and never falls back to a remote speech service. A compatible browser language pack is needed; the first installation may download that pack to the device. If this is unavailable, type the same brief into the box. Grant microphone access to the local page when the browser asks.

Uploaded project documents are stored locally under `backend/uploads/` (ignored by Git). CSV and XLSX rows and selectable PDF text are extracted for manual correction and confirmation in the review panel. No OCR or automatic floor-plan-to-model conversion is currently implemented.

Typed conversation history is local and project-scoped. Voice recognition, when available, runs in the browser's on-device mode; raw audio is not sent to the ConstructMind API.
