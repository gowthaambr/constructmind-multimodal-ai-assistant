#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
API_PID=""
WEB_PID=""
API_PORT="8004"
WEB_PORT="5179"
API_URL="http://127.0.0.1:${API_PORT}"
WEB_URL="http://127.0.0.1:${WEB_PORT}"

stop_servers() {
  [[ -z "$WEB_PID" ]] || kill "$WEB_PID" 2>/dev/null || true
  [[ -z "$API_PID" ]] || kill "$API_PID" 2>/dev/null || true
}
trap stop_servers EXIT INT TERM

restart_owned_listener() {
  local port="$1" expected_dir="$2" expected_command="$3" pid process_dir process_command process_files owned
  command -v lsof >/dev/null 2>&1 || return 0
  while read -r pid; do
    [[ -n "$pid" ]] || continue
    process_dir="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1)"
    process_command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
    owned=0
    if [[ "$process_dir" == "$expected_dir" && "$process_command" == *"$expected_command"* ]]; then
      owned=1
    elif [[ "$process_dir" == "$expected_dir" && -z "$process_command" ]]; then
      # Managed macOS shells may hide `ps` command text while still allowing lsof.
      # Confirm the app-specific runtime files before restarting that listener.
      process_files="$(lsof -p "$pid" 2>/dev/null || true)"
      if [[ "$expected_command" == "vite" && "$process_files" == *"$expected_dir/node_modules/"* ]]; then owned=1; fi
      if [[ "$expected_command" == "uvicorn app.main:app" && "$process_files" == *"$expected_dir/.venv/lib/"* ]]; then owned=1; fi
    fi
    if [[ "$owned" == 1 ]]; then
      echo "Restarting this project's existing local service on port $port..."
      kill "$pid" 2>/dev/null || true
      for _ in {1..10}; do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.2
      done
    else
      echo "Port $port is already being used by another application. Close that service, then run this launcher again."
      exit 1
    fi
  done < <(lsof -nP -t -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | sort -u)
}

# A previously launched ConstructMind copy can otherwise keep serving stale code.
restart_owned_listener "$API_PORT" "$PROJECT_DIR/backend" "uvicorn app.main:app"
restart_owned_listener "$WEB_PORT" "$PROJECT_DIR/frontend" "vite"

if [[ ! -x "$PROJECT_DIR/backend/.venv/bin/python" ]]; then
  echo "Backend setup is missing. Run: cd \"$PROJECT_DIR/backend\" && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi
if [[ ! -d "$PROJECT_DIR/frontend/node_modules" ]]; then
  echo "Frontend setup is missing. Run: cd \"$PROJECT_DIR/frontend\" && npm install"
  exit 1
fi

if ! curl --silent --fail "$API_URL/health" >/dev/null; then
  cd "$PROJECT_DIR/backend"
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" --reload --reload-dir "$PROJECT_DIR/backend/app" --reload-dir "$PROJECT_DIR/backend/alembic" &
  API_PID=$!
  echo "Starting the local API and preparing the demo database..."
  api_ready=0
  for _ in {1..90}; do
    if curl --silent --fail "$API_URL/health" >/dev/null; then
      api_ready=1
      break
    fi
    if ! kill -0 "$API_PID" 2>/dev/null; then
      echo "The API stopped during startup. See the error above."
      exit 1
    fi
    sleep 1
  done
  [[ "$api_ready" == 1 ]] || { echo "The API did not become ready within 90 seconds."; exit 1; }
else
  echo "Using the local API already running on port $API_PORT."
fi

if ! curl --silent --fail "$WEB_URL/health" | grep -q '"status":"ok"'; then
  if curl --silent --fail "$WEB_URL/" >/dev/null; then
    echo "Port $WEB_PORT is occupied by a web server without the ConstructMind API proxy. Stop it and run this launcher again."
    exit 1
  fi
  cd "$PROJECT_DIR/frontend"
  node ./node_modules/vite/bin/vite.js --config vite.demo.config.ts --host 127.0.0.1 --port "$WEB_PORT" --strictPort &
  WEB_PID=$!
  echo "Starting the local web app..."
  web_ready=0
  for _ in {1..30}; do
    if ! kill -0 "$WEB_PID" 2>/dev/null; then
      echo "The web app stopped during startup. See the error above."
      exit 1
    fi
    if curl --silent --fail "$WEB_URL/health" | grep -q '"status":"ok"'; then
      web_ready=1
      break
    fi
    sleep 1
  done
  [[ "$web_ready" == 1 ]] || { echo "The API proxy did not become ready on port 5178."; exit 1; }
else
  echo "Using the local web app already running on port $WEB_PORT."
fi

if ! open "$WEB_URL/"; then
  echo "Open $WEB_URL/ in your browser to view the demo."
fi
echo "ConstructMind is running locally at $WEB_URL/"
echo "No hosted services are required. Keep this window open; press Control-C to stop services started here."

if [[ -n "$WEB_PID" ]]; then
  wait "$WEB_PID"
elif [[ -n "$API_PID" ]]; then
  wait "$API_PID"
else
  echo "Both services were already running. Close this window when finished."
  while true; do sleep 3600; done
fi
