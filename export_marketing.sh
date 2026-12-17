#!/bin/sh
# Download the marketing opt-in list (email, opted_in_at, source) as CSV.
# Usage: ./export_marketing.sh [output.csv]   (default: marketing-optins-YYYYMMDD.csv)
# Reads the admin token from .admin_token next to this script (chmod 600); never prints it.
set -eu
DIR=$(cd "$(dirname "$0")" && pwd)
OUT="${1:-marketing-optins-$(date +%Y%m%d).csv}"
BASE="${YUPHIRED_BASE:-https://yuphired.com}"
[ -r "$DIR/.admin_token" ] || { echo "missing $DIR/.admin_token" >&2; exit 1; }
CODE=$(curl -sS -o "$OUT" -w '%{http_code}' -H @- "$BASE/api/admin/marketing.csv" <<HDR
Authorization: Bearer $(cat "$DIR/.admin_token")
HDR
)
if [ "$CODE" != "200" ]; then rm -f "$OUT"; echo "export failed (HTTP $CODE)" >&2; exit 1; fi
chmod 600 "$OUT"
echo "Saved $(($(wc -l < "$OUT") - 1)) opted-in emails to $OUT"
