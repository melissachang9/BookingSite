#!/usr/bin/env bash
# Run on the machine that has your data. Bundles .env, the database and uploaded files
# into ONE file (booking-transfer.tgz) that you carry to the new computer yourself.
# The bundle contains secrets: never commit it, email it or put it in chat.
set -euo pipefail
cd "$(dirname "$0")/../.."

OUT="${1:-$HOME/Desktop/booking-transfer.tgz}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

docker compose ps --status running db | grep -q db || { echo "Start the stack first: docker compose up -d"; exit 1; }

echo "Dumping database..."
docker compose exec -T db pg_dump -U booking --clean --if-exists --no-owner booking_platform > "$TMP/db.sql"

echo "Archiving uploaded files..."
docker compose exec -T backend tar czf - -C /media . > "$TMP/media.tgz"

[ -f .env ] && cp .env "$TMP/env" || echo "(no .env found, skipping)"
[ -f deploy/.env.production ] && cp deploy/.env.production "$TMP/env.production" || true

tar czf "$OUT" -C "$TMP" .
chmod 600 "$OUT"
echo "Done: $OUT"
echo "Copy it to the new computer (AirDrop / USB / password manager), then delete it from here."
