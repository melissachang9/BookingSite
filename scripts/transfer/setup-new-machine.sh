#!/usr/bin/env bash
# Run on the NEW computer, inside the cloned repo:
#   ./scripts/transfer/setup-new-machine.sh [path/to/booking-transfer.tgz]
# Without a bundle you get a fresh stack with demo data and an empty .env.
set -euo pipefail
cd "$(dirname "$0")/../.."

BUNDLE="${1:-}"
command -v docker >/dev/null || { echo "Install Docker Desktop first: https://www.docker.com/products/docker-desktop"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is installed but not running. Open Docker Desktop and retry."; exit 1; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ -n "$BUNDLE" ]; then
  [ -f "$BUNDLE" ] || { echo "Bundle not found: $BUNDLE"; exit 1; }
  tar xzf "$BUNDLE" -C "$TMP"
  if [ -f "$TMP/env" ]; then
    [ -f .env ] && cp .env ".env.bak.$(date +%s)"
    cp "$TMP/env" .env && chmod 600 .env
    echo "Restored .env"
  fi
  if [ -f "$TMP/env.production" ]; then
    mkdir -p deploy && cp "$TMP/env.production" deploy/.env.production && chmod 600 deploy/.env.production
  fi
elif [ ! -f .env ]; then
  touch .env
  echo "Created an empty .env (add your Stripe/Twilio/Resend keys later)."
fi

echo "Building and starting containers (first build takes a few minutes)..."
docker compose up -d --build

echo "Waiting for the backend to be healthy..."
for _ in $(seq 1 90); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' booking-platform-backend 2>/dev/null)" = healthy ] && break
  sleep 2
done

if [ -f "$TMP/db.sql" ]; then
  echo "Restoring database..."
  docker compose stop backend
  docker compose exec -T db psql -U booking -d booking_platform -v ON_ERROR_STOP=1 -q < "$TMP/db.sql"
  if [ -f "$TMP/media.tgz" ]; then
    echo "Restoring uploaded files..."
    docker compose start backend
    docker compose exec -T backend tar xzf - -C /media < "$TMP/media.tgz"
  fi
  docker compose start backend
fi

echo
echo "Ready:  dashboard http://localhost:5173   storefront http://localhost:3001   API http://localhost:8000/api/v1/health/ready"
