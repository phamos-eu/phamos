#!/usr/bin/env bash
# Ophice load test (phamos/phamos#2430): seed, measure server and browser, clean, add a row.
#
#   ophice_frontend/loadtest/run.sh "before #2431"
#
# Measures the code of the checkout this script is in, without touching the bench's own checkout:
# - Python: a server of its own (bench serve on $PORT) with this checkout first on PYTHONPATH;
# - the page: this checkout's SPA build (yarn build in ophice_frontend first), served to the
#   browser by measure.mjs.
# The seed only makes marked records (see phamos/ophice/loadtest.py) and clean removes them, also
# when a step fails. Needs: the bench running (MariaDB, Redis), Google Chrome, and once
# `yarn install` in this folder.
#
# Env: BENCH (~/frappe-bench), SITE (dev.localhost), PORT (8031).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CHECKOUT="$(cd "$HERE/../.." && pwd)"
BENCH="${BENCH:-$HOME/frappe-bench}"
SITE="${SITE:-dev.localhost}"
PORT="${PORT:-8031}"
NOTE="${1:-}"
BUILD="$CHECKOUT/phamos/public/ophice"
TMP="$(mktemp -d)"

[ -f "$BUILD/index.html" ] || { echo "No SPA build in $BUILD: run yarn build in ophice_frontend first." >&2; exit 1; }
[ -d "$HERE/node_modules/playwright-core" ] || { echo "Run yarn install in $HERE first." >&2; exit 1; }

export PYTHONPATH="$CHECKOUT"
cd "$BENCH"

SERVER_PID=""
MOVER_PID=""
SEEDED=""
cleanup() {
	[ -n "$MOVER_PID" ] && kill "$MOVER_PID" 2>/dev/null || true
	[ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null || true
	if [ -n "$SEEDED" ]; then
		echo "Cleaning up the load-test data …"
		bench --site "$SITE" execute phamos.ophice.loadtest.clean
	fi
	rm -rf "$TMP"
}
trap cleanup EXIT

# A TCP check: any listener counts, not only one that speaks HTTP.
if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
	echo "Port $PORT is already in use: set PORT to a free one." >&2
	exit 1
fi
echo "Seeding …"
bench --site "$SITE" execute phamos.ophice.loadtest.seed
SEEDED=1

echo "Starting a server for this checkout on port $PORT …"
bench --site "$SITE" serve --port "$PORT" --noreload >"$TMP/serve.log" 2>&1 &
SERVER_PID=$!
up=""
for _ in $(seq 1 60); do
	if curl -fs -o /dev/null "http://127.0.0.1:$PORT/api/method/ping"; then up=1; break; fi
	sleep 1
done
[ -n "$up" ] || { echo "The server did not start:" >&2; tail -n 30 "$TMP/serve.log" >&2; exit 1; }

echo "Measuring the server …"
bench --site "$SITE" execute phamos.ophice.loadtest.measure --kwargs "{'out': '$TMP/server.json'}" >/dev/null
cat "$TMP/server.json"

# The chips keep moving (and online) while the browser looks.
bench --site "$SITE" execute phamos.ophice.loadtest.move --kwargs "{'seconds': 120}" >/dev/null 2>&1 &
MOVER_PID=$!

SID="$(bench --site "$SITE" execute phamos.ophice.loadtest.session | tr -d '"[:space:]')"
echo "Measuring the browser …"
node "$HERE/measure.mjs" --base "http://127.0.0.1:$PORT" --sid "$SID" --build "$BUILD" \
	--server "$TMP/server.json" --results "$HERE/results.md" \
	--commit "$(git -C "$CHECKOUT" rev-parse --short HEAD)" --note "$NOTE" ${SHOTS:+--shots "$SHOTS"}
