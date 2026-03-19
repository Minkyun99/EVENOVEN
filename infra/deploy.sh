#!/usr/bin/env bash

set -Eeuo pipefail

APP_ROOT="/home/ubuntu/apps/S14P21B209"
BACKEND_DIR="${APP_ROOT}/backend"
FRONTEND_DIR="${APP_ROOT}/frontend/bakery-detail-web"
BACKEND_ENV="${BACKEND_DIR}/.env"
FRONTEND_ENV="${FRONTEND_DIR}/.env.production.local"
BACKEND_SERVICE="backend.service"
FRONTEND_SERVICE="frontend.service"
BACKEND_CURRENT_JAR="${BACKEND_DIR}/target/backend-current.jar"

log() {
  printf '[deploy] %s\n' "$1"
}

require_dir() {
  local dir="$1"
  if [[ ! -d "$dir" ]]; then
    printf '[deploy] missing directory: %s\n' "$dir" >&2
    exit 1
  fi
}

require_file() {
  local file="$1"
  if [[ ! -f "$file" ]]; then
    printf '[deploy] missing file: %s\n' "$file" >&2
    exit 1
  fi
}

require_command() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    printf '[deploy] missing command: %s\n' "$cmd" >&2
    exit 1
  fi
}

validate_node() {
  local major
  major="$(node -p "process.versions.node.split('.')[0]")"
  if (( major < 20 )); then
    printf '[deploy] Node.js 20+ is required. current=%s\n' "$(node -v)" >&2
    exit 1
  fi
}

validate_jwt_secret() {
  local jwt_secret
  jwt_secret="$(grep -E '^JWT_SECRET=' "$BACKEND_ENV" | tail -n 1 | cut -d '=' -f 2-)"

  if [[ -z "$jwt_secret" ]]; then
    printf '[deploy] JWT_SECRET is missing in %s\n' "$BACKEND_ENV" >&2
    exit 1
  fi

  if (( ${#jwt_secret} < 32 )); then
    printf '[deploy] JWT_SECRET must be at least 32 characters to avoid WeakKeyException\n' >&2
    exit 1
  fi
}

trap 'printf "[deploy] failed at line %s\n" "${LINENO}" >&2' ERR

require_command git
require_command sed
require_command java
require_command node
require_command npm

require_dir "$APP_ROOT"
require_dir "$BACKEND_DIR"
require_dir "$FRONTEND_DIR"
require_file "$BACKEND_ENV"
require_file "$FRONTEND_ENV"

log "Normalize env line endings"
sed -i 's/\r$//' "$BACKEND_ENV"
sed -i 's/\r$//' "$FRONTEND_ENV"

log "Validate runtime prerequisites"
validate_node
validate_jwt_secret

log "Move to project directory"
cd "$APP_ROOT"

log "Sync main branch"
git fetch origin main
git checkout main
git pull --ff-only origin main

log "Build backend"
(
  cd "$BACKEND_DIR"
  chmod +x ./mvnw
  ./mvnw clean package -DskipTests
)

BACKEND_JAR="$(find "${BACKEND_DIR}/target" -maxdepth 1 -type f -name '*.jar' ! -name '*original*.jar' ! -name 'backend-current.jar' | sort | tail -n 1)"
if [[ -z "${BACKEND_JAR}" ]]; then
  printf '[deploy] backend jar not found in %s\n' "${BACKEND_DIR}/target" >&2
  exit 1
fi
install -m 0644 "$BACKEND_JAR" "$BACKEND_CURRENT_JAR"

log "Build frontend"
(
  cd "$FRONTEND_DIR"
  npm ci
  npm run build
)

log "Reload systemd units"
sudo /usr/bin/systemctl daemon-reload

log "Restart services"
sudo /usr/bin/systemctl restart "$BACKEND_SERVICE"
sudo /usr/bin/systemctl restart "$FRONTEND_SERVICE"

log "Verify services"
sudo /usr/bin/systemctl is-active --quiet "$BACKEND_SERVICE"
sudo /usr/bin/systemctl is-active --quiet "$FRONTEND_SERVICE"

log "Deployment completed"
