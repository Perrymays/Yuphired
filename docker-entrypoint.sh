#!/bin/sh
# Start nginx, the background job-refresh loop, and the /api/ server
# in the same container.
# Refresh every 6 hours (Remotive asks for no more than 4 fetches/day;
# Jobicy and Himalayas advise infrequent polling, not on minute 00).
#
# The machine auto-stops when idle, and the root filesystem resets on every
# start. jobs.json is therefore persisted on the /data volume and restored
# before nginx starts, so a cold start never serves the stale image seed.
set -eu
REFRESH="${REFRESH_SECONDS:-21600}"
OFFSET="${REFRESH_OFFSET_SECONDS:-180}"
WEB_JOBS="${JOBS_JSON_PATH:-/usr/share/nginx/html/jobs.json}"
PERSIST_JOBS="${JOBS_PERSIST_PATH:-/data/jobs.json}"

valid_jobs() {
  python3 - "$1" <<'PY' >/dev/null 2>&1
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if isinstance(d, dict) and len(d.get("jobs") or []) > 0 else 1)
PY
}

persist_jobs() {
  if [ -d "$(dirname "$PERSIST_JOBS")" ] && valid_jobs "$WEB_JOBS"; then
    cp "$WEB_JOBS" "$PERSIST_JOBS.tmp" && mv "$PERSIST_JOBS.tmp" "$PERSIST_JOBS" \
      && echo "Persisted jobs.json to $PERSIST_JOBS"
  fi
}

# Rebuild the state/job-type landing pages from jobs.json (+ direct jobs) and ping IndexNow for
# anything new or changed. Never fatal: the site keeps serving the previous pages on failure.
run_seo() {
  python3 /usr/local/bin/seo_pages.py || echo "seo_pages.py failed (keeping previous landing pages)" >&2
}

run_refresh() {
  if python3 /usr/local/bin/refresh_jobs.py; then
    persist_jobs || true
    run_seo
  else
    echo "refresh_jobs.py failed (keeping previous jobs.json)" >&2
  fi
}

# Restore the last good refresh from the volume (newer than the image seed).
if [ -f "$PERSIST_JOBS" ] && valid_jobs "$PERSIST_JOBS"; then
  cp "$PERSIST_JOBS" "$WEB_JOBS.tmp" && mv "$WEB_JOBS.tmp" "$WEB_JOBS"
  echo "Restored jobs.json from $PERSIST_JOBS"
fi

# Landing pages live in the (non-persistent) container filesystem, so rebuild them before nginx starts.
# No IndexNow ping here (nginx is not up yet); the background loop below pings once the site is serving.
SEO_PING=0 python3 /usr/local/bin/seo_pages.py || echo "seo_pages.py failed at startup" >&2
export SEO_AUTOREGEN=1

# Seconds since the last persisted refresh (huge if none).
age_seconds() {
  if [ -f "$PERSIST_JOBS" ]; then
    echo $(( $(date +%s) - $(stat -c %Y "$PERSIST_JOBS") ))
  else
    echo 999999999
  fi
}

(
  sleep 20 || true
  run_seo
  AGE=$(age_seconds)
  if [ "$AGE" -ge "$REFRESH" ]; then
    echo "Startup refresh (last refresh ${AGE}s ago)"
    run_refresh
    WAIT="$REFRESH"
  else
    WAIT=$(( REFRESH - AGE ))
    echo "Skipping startup refresh: last refresh ${AGE}s ago; next in ${WAIT}s"
  fi
  sleep "$WAIT" || true
  sleep "$OFFSET" || true
  while true; do
    run_refresh
    sleep "$REFRESH" || true
  done
) &

api_loop() {
  while true; do
    python3 /usr/local/bin/api_server.py || echo "api_server.py exited; restarting in 2s" >&2
    sleep 2 || true
  done
}
api_loop &

exec nginx -g "daemon off;"
