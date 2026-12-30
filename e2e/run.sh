#!/usr/bin/env bash
# Plays the real app in a real browser: ./e2e/run.sh [playwright arguments]
#
# Everything runs in a Docker Compose project of its own with its own ports and database,
# which is removed afterwards. Saved games are never touched, and no AI service is called.
set -euo pipefail
cd "$(dirname "$0")"

PROJECT=chronoscroll-e2e # never the app's own project: it is removed with its data
export WEB_PORT=18080 API_PORT=18000 DB_PORT=15433 STANDIN_PORT=18234 BIND_ADDRESS=127.0.0.1
# Nothing real may answer: no keys, and the only model server is the test's own stand-in.
export ANTHROPIC_API_KEY='' OPENAI_COMPAT_NAME='' OPENAI_COMPAT_BASE_URL='' OPENAI_COMPAT_API_KEY=''
export LMSTUDIO_BASE_URL="http://127.0.0.1:$STANDIN_PORT/v1"
export DEFAULT_PROVIDER=mock DEFAULT_MODEL=scripted ALLOW_REMOTE_HOSTING=false
export PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
export COMPOSE_PROFILES='' # whatever .env switches on is not part of the test

if [[ -z ${CHROMIUM_PATH:-} ]]; then
  for name in chromium chromium-browser google-chrome-stable google-chrome; do
    if CHROMIUM_PATH=$(command -v "$name"); then break; fi
  done
fi
if [[ ! -x ${CHROMIUM_PATH:-} ]]; then
  echo "This test needs Chromium or Chrome. Install one, or set CHROMIUM_PATH to it." >&2
  exit 2
fi
export CHROMIUM_PATH

for port in $WEB_PORT $API_PORT $DB_PORT $STANDIN_PORT; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "Port $port is in use. Is another run of this test still going?" >&2
    exit 2
  fi
done

compose() { docker compose -p "$PROJECT" -f ../docker-compose.yml "$@"; }

finish() {
  status=$?
  trap - EXIT INT TERM
  if ((status)); then
    mkdir -p results
    compose logs --no-color >results/app.log 2>&1 || true
    echo "Failed. Screenshots, traces and the app's log are in e2e/results/" >&2
  fi
  compose down --volumes --rmi local --remove-orphans >/dev/null 2>&1 || true
  exit "$status"
}
trap finish EXIT
trap 'exit 130' INT TERM

rm -rf results
[[ -d node_modules/@playwright/test ]] || npm ci --no-audit --no-fund
echo "Starting the app..."
if ! compose up --detach --build --wait >start.log 2>&1; then
  mkdir -p results && mv start.log results/
  echo "The app did not start; see e2e/results/start.log" >&2
  exit 1
fi
rm -f start.log
npx playwright test "$@"
