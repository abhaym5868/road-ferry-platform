#!/usr/bin/env bash
set -euo pipefail

DEPLOY_ENV="${1:?Usage: deploy_ec2.sh <staging|production> <ghcr-image-ref>}"
APP_IMAGE="${2:?Usage: deploy_ec2.sh <staging|production> <ghcr-image-ref>}"
DEPLOY_DIR="${EC2_DEPLOY_DIR:-/opt/road-ferry}"
ENV_FILE="/etc/road-ferry/${DEPLOY_ENV}.env"
STATE_FILE="/var/lib/road-ferry/${DEPLOY_ENV}_last_good_image"
COMPOSE_FILE="${DEPLOY_DIR}/docker/docker-compose.prod.yml"

mkdir -p /var/lib/road-ferry

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Environment file not found: $ENV_FILE" >&2
  exit 1
fi

PREV_IMAGE=""
if [[ -f "$STATE_FILE" ]]; then
  PREV_IMAGE="$(cat "$STATE_FILE")"
fi

echo "[${DEPLOY_ENV}] Pulling image ${APP_IMAGE}..."
docker pull "$APP_IMAGE"

echo "[${DEPLOY_ENV}] Running database migrations..."
docker run --rm --env-file "$ENV_FILE" "$APP_IMAGE" python manage.py migrate --noinput

echo "[${DEPLOY_ENV}] Starting updated web container..."
export APP_IMAGE ENV_FILE DEPLOY_ENV
docker compose -f "$COMPOSE_FILE" up -d --remove-orphans

echo "[${DEPLOY_ENV}] Verifying readiness endpoint..."
for i in $(seq 1 12); do
  container_id="$(docker compose -f "$COMPOSE_FILE" ps -q web)"
  if [[ -n "$container_id" && "$(docker inspect --format '{{.State.Health.Status}}' "$container_id")" == healthy ]]; then
    echo "$APP_IMAGE" > "$STATE_FILE"
    echo "[${DEPLOY_ENV}] Deployment healthy: ${APP_IMAGE}"
    exit 0
  fi
  sleep 5
done

echo "[${DEPLOY_ENV}] ERROR: Health check failed!" >&2
if [[ -n "$PREV_IMAGE" ]]; then
  echo "[${DEPLOY_ENV}] To roll back run: bash $0 ${DEPLOY_ENV} ${PREV_IMAGE}" >&2
fi
exit 1
