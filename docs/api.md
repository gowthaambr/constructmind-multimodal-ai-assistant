# API (milestone 2)

All API bodies and responses use JSON except `DELETE /api/projects/{id}`, which returns 204.

- `GET /api/projects` lists projects and nested canonical models.
- `POST /api/projects` creates a project and optionally its initial model.
- `GET /api/projects/{id}` reads a project and model.
- `PATCH /api/projects/{id}` updates project metadata.
- `DELETE /api/projects/{id}` removes the project and nested model.
- `PUT /api/projects/{id}/model` replaces the model and increments its version.
- `POST /api/projects/{id}/building-brief` accepts `{ "brief": "..." }` with width and length in metres, then drafts a validated multi-level model with rooms, walls, openings, roofs, and starter furniture. This local template requires review and preserves rooms referenced by BOQ/planning records.
- `GET/POST /api/projects/{id}/boq` lists or adds explicit-rate, room-linked area BOQ items.
- `PATCH/DELETE /api/projects/{id}/boq/{item_id}` edits or removes a BOQ item.
- `POST /api/projects/{id}/boq/import` atomically imports up to 1,000 reviewed, room-mapped rows with explicit non-negative rates.
- `POST /api/projects/{id}/schedule/tasks/import` atomically imports up to 1,000 reviewed schedule rows.
- `POST /api/projects/{id}/procurement/import` atomically imports up to 1,000 reviewed procurement rows.
- `PATCH/DELETE /api/projects/{id}/boq/{item_id}` updates or removes a BOQ item.
- `GET /api/project` and `POST /api/room/width` retain the milestone 1 demo UI contract.

Metric units are the only supported unit system. Room dimensions must be > 0 and ≤ 10,000 m. Level height must be > 0 and ≤ 1,000 m. Missing resources return 404, duplicate project ids return 409, and invalid requests return 422.

Each room can store up to four rectangular perimeter walls with a side, height, thickness, and material. A wall can contain rectangular door or window openings, each with an offset, width, height, and sill height; the API rejects out-of-bounds or overlapping openings. Rooms also store furniture position and dimensions, and an optional flat or gable roof with thickness, overhang, pitch, and material. These fields are part of the canonical model payload returned by `GET /api/projects/{id}/model` and saved through the same `PUT` endpoint. The viewer offers exterior and furnished interior views for the selected room. Non-rectangular wall layouts and structural validation are not included.
- `POST /api/projects/{id}/changes/preview` stores a before/after proposal without mutating the model.
- `POST /api/projects/{id}/changes/{change_id}/apply` applies only with `{ "confirmed": true }` and rejects stale previews.
- `POST /api/projects/{id}/changes/{change_id}/reject` rejects a pending proposal.
- `GET /api/projects/{id}/changes` returns persisted change history.
- `POST /api/projects/{id}/changes/{change_id}/undo` safely reverses the latest compatible applied change and records an undo event.

A preview records the model version. Applying requires that version and the before values to remain unchanged. Undo requires the model still to be at the exact version and after values created by the target change.
- `POST /api/projects/{id}/requests/parse` interprets a typed request into a validated room-width proposal and reports ambiguity rather than guessing.
- `GET /api/capabilities` reports deterministic functionality and optional local model availability.

The deterministic parser supports explicit metric room widths and relative widening. The optional Ollama adapter runs only when explicitly enabled, the configured model tag is present in the local runtime, and the endpoint is loopback. Provider errors fall back to deterministic parsing; no project files or requests are sent to hosted APIs.
- `GET /api/projects/{id}/documents`, `POST /api/projects/{id}/documents` list/upload local PDF, CSV, or XLSX files.
- `GET /api/projects/{id}/documents/{document_id}`, `PUT /api/projects/{id}/documents/{document_id}/review`, and `DELETE /api/projects/{id}/documents/{document_id}` inspect, correct/confirm, or remove an upload.

Uploads are limited to 20 MB and stored under the backend's ignored `uploads/` directory. Extraction is a proposal requiring review. CSV/XLSX tabular extraction and selectable PDF text extraction are supported. Scanned PDFs and automatic floor-plan geometry extraction are not supported; they are marked with a review note instead of guessed dimensions.
- `GET /api/projects/{id}/conversation`, `POST /api/projects/{id}/conversation` persist typed project-scoped requests and assistant interpretations. The assistant proposes a supported change but does not apply it.
- `GET/POST /api/projects/{id}/schedule/tasks` lists or adds tasks; `PATCH/DELETE /api/projects/{id}/schedule/tasks/{task_id}` edits or removes one.
- `GET/POST /api/projects/{id}/procurement` lists or adds area-based inputs; `PATCH/DELETE /api/projects/{id}/procurement/{item_id}` edits or removes one.

Schedule and procurement bulk imports validate all rows and room references before saving any of them. Each imported row is assigned to the room selected in the review screen; optional impact rules remain unknown when the source does not provide them.
- `GET /api/projects/{id}/verification` runs independent geometry, level, and BOQ reference checks.
- `POST /api/projects/{id}/reports`, `GET /api/projects/{id}/reports`, `GET /api/projects/{id}/reports/{report_id}` create, list, or read saved report data; `GET /api/projects/{id}/reports/{report_id}/download` returns a formatted PDF.

Schedule duration deltas are calculated only when a supplied task includes `width_change_days_per_m`. Procurement quantity deltas use the supplied `quantity_per_m2`; cost and lead time remain unknown when those inputs are absent. Reports include evidence IDs and calculation assumptions, and make no engineering-safety claims.
