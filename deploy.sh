#!/usr/bin/env bash
# PLAN_010: deploy this app to the homelab dev CT (192.168.2.183). LAN-only.
# One dumb invocation: ./deploy.sh  — non-interactive, idempotent, agent-safe.
set -euo pipefail
SSH="ssh -o BatchMode=yes -o ConnectTimeout=5 deploy@192.168.2.183"
CT_DIR="/opt/rcn-scraper"
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.ct.yml --env-file .env up -d --build --remove-orphans"
HEALTH_URL="http://192.168.2.183:4200/"
tar czf - --exclude=.git --exclude=node_modules --exclude=dist --exclude=.next --exclude=coverage . \
  | $SSH "mkdir -p '$CT_DIR' && tar xzf - -C '$CT_DIR'"
$SSH "cd '$CT_DIR' && $COMPOSE" >/dev/null
curl --max-time 5 -fsS -o /dev/null "$HEALTH_URL" && echo "healthy: $HEALTH_URL" || {
  for i in $(seq 1 60); do curl --max-time 5 -fsS -o /dev/null "$HEALTH_URL" && echo "healthy: $HEALTH_URL" && exit 0; sleep 5; done
  echo "health check failed after 5 min: $HEALTH_URL" >&2; exit 1; }
