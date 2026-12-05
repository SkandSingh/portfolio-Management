#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
api_port="${PORTFOLIO_API_PORT:-8000}"
ui_port="${PORTFOLIO_UI_PORT:-3000}"
provided_snapshot="${PORTFOLIO_DB:-}"
snapshot="${provided_snapshot:-results/startup-stress.sqlite}"
export NEXT_PUBLIC_PORTFOLIO_API="http://127.0.0.1:$api_port"
export PORTFOLIO_UI_ORIGINS="http://127.0.0.1:$ui_port,http://localhost:$ui_port"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.uv-cache}"
export PORTFOLIO_DB="$snapshot"
export NEXT_TELEMETRY_DISABLED=1

uv sync --locked --no-dev
if [ -z "$provided_snapshot" ]; then
    uv run --locked --no-dev python -m portfolioguard.replay --scenario stress --output "$snapshot"
elif [ ! -f "$snapshot" ]; then
    printf 'Snapshot does not exist: %s\n' "$snapshot" >&2
    exit 1
fi
# npm ci is required after package-lock changes or on a fresh checkout.
lock_hash="$(git hash-object dashboard/package-lock.json)"
stamp=dashboard/node_modules/.portfolio-lock
if [ ! -r "$stamp" ] || [ "$(cat "$stamp")" != "$lock_hash" ]; then
    npm --prefix dashboard ci --cache "${npm_config_cache:-$PWD/.npm-cache}" --prefer-offline --no-audit --no-fund
    printf '%s\n' "$lock_hash" > "$stamp"
fi
npm --prefix dashboard run build
api_pid=
ui_pid=
cleanup() {
    [ -z "$api_pid" ] || kill "$api_pid" 2>/dev/null || true
    [ -z "$ui_pid" ] || kill "$ui_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
uv run --no-sync python -m uvicorn portfolioguard.api:app --host 127.0.0.1 --port "$api_port" &
api_pid=$!
node dashboard/node_modules/next/dist/bin/next start dashboard --hostname 127.0.0.1 --port "$ui_port" &
ui_pid=$!
for path in "$NEXT_PUBLIC_PORTFOLIO_API/run" "http://127.0.0.1:$ui_port"; do
    tries=0
    until curl -fsS "$path" >/dev/null 2>&1; do
        kill -0 "$api_pid" "$ui_pid" 2>/dev/null || exit 1
        tries=$((tries + 1))
        [ "$tries" -lt 100 ] || { printf 'Startup failed at %s\n' "$path" >&2; exit 1; }
        sleep 0.1
    done
done
printf 'PortfolioGuard is ready at http://127.0.0.1:%s\n' "$ui_port"
while kill -0 "$api_pid" "$ui_pid" 2>/dev/null; do sleep 1; done
exit 1
