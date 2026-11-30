#!/usr/bin/env sh
set -eu
(cd backend && .venv/bin/pytest -q)
(cd frontend && npm test && npm run check && npm run build)
