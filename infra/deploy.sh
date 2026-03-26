#!/usr/bin/env bash

set -Eeuo pipefail

APP_ROOT="/home/ubuntu/apps/S14P21B209"
BACKEND_DIR="${APP_ROOT}/backend"
FRONTEND_DIR="${APP_ROOT}/frontend"
DETAIL_FRONTEND_DIR="${FRONTEND_DIR}/bakery-detail-web"
AI_CHATBOT_DIR="${APP_ROOT}/ai/chatbot"
BACKEND_ENV="${BACKEND_DIR}/.env"
FRONTEND_ENV="${FRONTEND_DIR}/.env.production.local"
FRONTEND_ENV_FALLBACK="${FRONTEND_DIR}/frontend.env"
DETAIL_FRONTEND_ENV="${DETAIL_FRONTEND_DIR}/.env.production.local"
DETAIL_FRONTEND_ENV_FALLBACK="${DETAIL_FRONTEND_DIR}/bakery-detail-web.env.local"
AI_CHATBOT_ENV="${AI_CHATBOT_DIR}/.env"
AI_CHATBOT_ENV_FALLBACK="${AI_CHATBOT_DIR}/ai.chatbot.env"
AI_CHATBOT_REQUIREMENTS="${AI_CHATBOT_DIR}/requirements.deploy.txt"
FRONTEND_DIST_DIR="${FRONTEND_DIR}/dist"
FRONTEND_WEB_ROOT="/var/www/evenoven-frontend"
BACKEND_SERVICE="backend.service"
FRONTEND_SERVICE="frontend.service"
AI_CHATBOT_SERVICE="ai-chatbot.service"
CHATBOT_WORKER_SERVICE="chatbot-worker.service"
BACKEND_CURRENT_JAR="${BACKEND_DIR}/target/backend-current.jar"
SYSTEMD_DIR="/etc/systemd/system"
NGINX_AVAILABLE_DIR="/etc/nginx/sites-available"
NGINX_ENABLED_DIR="/etc/nginx/sites-enabled"
HAS_BACKEND=false
HAS_FRONTEND=false
HAS_DETAIL_FRONTEND=false
HAS_AI_CHATBOT=false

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

get_env_value() {
  local file="$1"
  local key="$2"
  grep -E "^${key}=" "$file" | tail -n 1 | cut -d '=' -f 2-
}

validate_redis_config() {
  local redis_host
  local redis_port

  redis_host="$(get_env_value "$BACKEND_ENV" "REDIS_HOST")"
  redis_port="$(get_env_value "$BACKEND_ENV" "REDIS_PORT")"

  if [[ -z "$redis_host" ]]; then
    printf '[deploy] REDIS_HOST is missing in %s\n' "$BACKEND_ENV" >&2
    exit 1
  fi

  if [[ -z "$redis_port" ]]; then
    printf '[deploy] REDIS_PORT is missing in %s\n' "$BACKEND_ENV" >&2
    exit 1
  fi
}

validate_ai_chatbot_config() {
  local gms_key

  gms_key="$(get_env_value "$AI_CHATBOT_ENV" "GMS_KEY")"

  if [[ -z "$gms_key" ]]; then
    printf '[deploy] GMS_KEY is missing in %s\n' "$AI_CHATBOT_ENV" >&2
    exit 1
  fi
}

ensure_local_redis() {
  local redis_host

  redis_host="$(get_env_value "$BACKEND_ENV" "REDIS_HOST")"

  case "$redis_host" in
    localhost|127.0.0.1)
      log "Start local redis-server"
      sudo /usr/bin/systemctl start redis-server
      log "Verify local redis-server"
      sudo /usr/bin/systemctl is-active --quiet redis-server
      ;;
  esac
}

detect_components() {
  HAS_BACKEND=false
  HAS_FRONTEND=false
  HAS_DETAIL_FRONTEND=false
  HAS_AI_CHATBOT=false

  if [[ -d "$BACKEND_DIR" && -f "${BACKEND_DIR}/pom.xml" ]]; then
    HAS_BACKEND=true
  fi

  if [[ -d "$FRONTEND_DIR" && -f "${FRONTEND_DIR}/package.json" ]]; then
    HAS_FRONTEND=true
  fi

  if [[ -d "$DETAIL_FRONTEND_DIR" && -f "${DETAIL_FRONTEND_DIR}/package.json" ]]; then
    HAS_DETAIL_FRONTEND=true
  fi

  if [[ -d "$AI_CHATBOT_DIR" && -f "${AI_CHATBOT_DIR}/index.py" ]]; then
    HAS_AI_CHATBOT=true
  fi
}

prepare_frontend_env() {
  if [[ -f "$FRONTEND_ENV" ]]; then
    return
  fi

  if [[ -f "$FRONTEND_ENV_FALLBACK" ]]; then
    log "Copy frontend.env to .env.production.local for Vite build"
    cp "$FRONTEND_ENV_FALLBACK" "$FRONTEND_ENV"
    return
  fi

  printf '[deploy] missing frontend env file: %s or %s\n' "$FRONTEND_ENV" "$FRONTEND_ENV_FALLBACK" >&2
  exit 1
}

prepare_detail_frontend_env() {
  if [[ -f "$DETAIL_FRONTEND_ENV" ]]; then
    return
  fi

  if [[ -f "$DETAIL_FRONTEND_ENV_FALLBACK" ]]; then
    log "Copy bakery-detail-web.env.local to .env.production.local for Next build"
    cp "$DETAIL_FRONTEND_ENV_FALLBACK" "$DETAIL_FRONTEND_ENV"
    return
  fi

  printf '[deploy] missing detail frontend env file: %s or %s\n' "$DETAIL_FRONTEND_ENV" "$DETAIL_FRONTEND_ENV_FALLBACK" >&2
  exit 1
}

prepare_ai_chatbot_env() {
  if [[ -f "$AI_CHATBOT_ENV" ]]; then
    return
  fi

  if [[ -f "$AI_CHATBOT_ENV_FALLBACK" ]]; then
    log "Copy ai.chatbot.env to .env for AI chatbot runtime"
    cp "$AI_CHATBOT_ENV_FALLBACK" "$AI_CHATBOT_ENV"
    return
  fi

  printf '[deploy] missing ai chatbot env file: %s or %s\n' "$AI_CHATBOT_ENV" "$AI_CHATBOT_ENV_FALLBACK" >&2
  exit 1
}

sync_runtime_configs() {
  log "Sync systemd service files"
  sudo install -m 0644 "${APP_ROOT}/infra/systemd/${BACKEND_SERVICE}" "${SYSTEMD_DIR}/${BACKEND_SERVICE}"
  sudo install -m 0644 "${APP_ROOT}/infra/systemd/${FRONTEND_SERVICE}" "${SYSTEMD_DIR}/${FRONTEND_SERVICE}"
  if [[ "$HAS_AI_CHATBOT" == true ]]; then
    sudo install -m 0644 "${APP_ROOT}/infra/systemd/${AI_CHATBOT_SERVICE}" "${SYSTEMD_DIR}/${AI_CHATBOT_SERVICE}"
    sudo install -m 0644 "${APP_ROOT}/infra/systemd/${CHATBOT_WORKER_SERVICE}" "${SYSTEMD_DIR}/${CHATBOT_WORKER_SERVICE}"
  fi

  log "Sync nginx site config"
  sudo install -m 0644 "${APP_ROOT}/infra/nginx/b209-app.conf" "${NGINX_AVAILABLE_DIR}/b209-app.conf"
  sudo ln -sfn "${NGINX_AVAILABLE_DIR}/b209-app.conf" "${NGINX_ENABLED_DIR}/b209-app.conf"
  sudo rm -f "${NGINX_ENABLED_DIR}/b209-app"

  log "Validate nginx config"
  sudo /usr/sbin/nginx -t
}

sync_frontend_assets() {
  require_dir "$FRONTEND_DIST_DIR"

  log "Sync frontend static assets"
  sudo rm -rf "$FRONTEND_WEB_ROOT"
  sudo install -d -m 0755 "$FRONTEND_WEB_ROOT"

  while IFS= read -r -d '' dir; do
    local rel_path
    rel_path="${dir#${FRONTEND_DIST_DIR}/}"
    if [[ "$rel_path" != "$dir" ]]; then
      sudo install -d -m 0755 "${FRONTEND_WEB_ROOT}/${rel_path}"
    fi
  done < <(find "$FRONTEND_DIST_DIR" -type d -print0)

  while IFS= read -r -d '' file; do
    local rel_path
    rel_path="${file#${FRONTEND_DIST_DIR}/}"
    sudo install -m 0644 "$file" "${FRONTEND_WEB_ROOT}/${rel_path}"
  done < <(find "$FRONTEND_DIST_DIR" -type f -print0)
}

prepare_worktree() {
  log "Reset deployment worktree"
  git reset --hard HEAD
  git clean -fd \
    -e backend/.env \
    -e frontend/.env.production.local \
    -e frontend/frontend.env \
    -e frontend/bakery-detail-web/.env.production.local \
    -e frontend/bakery-detail-web/bakery-detail-web.env.local \
    -e ai/chatbot/.env
}

trap 'printf "[deploy] failed at line %s\n" "${LINENO}" >&2' ERR

require_command git
require_command find
require_command sed
require_command install

require_dir "$APP_ROOT"

log "Move to project directory"
cd "$APP_ROOT"

prepare_worktree

log "Sync main branch"
git fetch origin main
git checkout main
git pull --ff-only origin main

detect_components

if [[ "$HAS_BACKEND" == false && "$HAS_FRONTEND" == false && "$HAS_DETAIL_FRONTEND" == false ]]; then
  log "No backend/frontend app directories found on this branch; syncing infra only"
fi

if [[ "$HAS_BACKEND" == true ]]; then
  require_command java
  require_file "$BACKEND_ENV"
  log "Normalize backend env line endings"
  sed -i 's/\r$//' "$BACKEND_ENV"
  log "Validate backend runtime prerequisites"
  validate_jwt_secret
  validate_redis_config
fi

if [[ "$HAS_AI_CHATBOT" == true ]]; then
  require_command python3
  prepare_ai_chatbot_env
  require_file "$AI_CHATBOT_ENV"
  require_file "$AI_CHATBOT_REQUIREMENTS"
  log "Normalize AI chatbot env line endings"
  sed -i 's/\r$//' "$AI_CHATBOT_ENV"
  if [[ -f "$AI_CHATBOT_ENV_FALLBACK" ]]; then
    sed -i 's/\r$//' "$AI_CHATBOT_ENV_FALLBACK"
  fi
  log "Validate AI chatbot runtime prerequisites"
  validate_ai_chatbot_config
fi

if [[ "$HAS_FRONTEND" == true ]]; then
  require_command node
  require_command npm
  prepare_frontend_env
  require_file "$FRONTEND_ENV"
  log "Normalize frontend env line endings"
  sed -i 's/\r$//' "$FRONTEND_ENV"
  if [[ -f "$FRONTEND_ENV_FALLBACK" ]]; then
    sed -i 's/\r$//' "$FRONTEND_ENV_FALLBACK"
  fi
  log "Validate frontend runtime prerequisites"
  validate_node
fi

if [[ "$HAS_DETAIL_FRONTEND" == true ]]; then
  require_command node
  require_command npm
  prepare_detail_frontend_env
  require_file "$DETAIL_FRONTEND_ENV"
  log "Normalize detail frontend env line endings"
  sed -i 's/\r$//' "$DETAIL_FRONTEND_ENV"
  if [[ -f "$DETAIL_FRONTEND_ENV_FALLBACK" ]]; then
    sed -i 's/\r$//' "$DETAIL_FRONTEND_ENV_FALLBACK"
  fi
  log "Validate detail frontend runtime prerequisites"
  validate_node
fi

if [[ "$HAS_BACKEND" == true ]]; then
  ensure_local_redis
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
else
  log "Skip backend build"
fi

if [[ "$HAS_FRONTEND" == true ]]; then
  log "Build frontend"
  (
    cd "$FRONTEND_DIR"
    npm ci
    npm run build
  )
  sync_frontend_assets
else
  log "Skip frontend build"
fi

if [[ "$HAS_DETAIL_FRONTEND" == true ]]; then
  log "Build detail frontend"
  (
    cd "$DETAIL_FRONTEND_DIR"
    npm ci
    npm run build
  )
else
  log "Skip detail frontend build"
fi

if [[ "$HAS_AI_CHATBOT" == true ]]; then
  log "Install AI chatbot runtime dependencies"
  (
    cd "$AI_CHATBOT_DIR"
    if [[ ! -d ".venv" ]]; then
      python3 -m venv .venv
    fi
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r "$AI_CHATBOT_REQUIREMENTS"
  )
else
  log "Skip AI chatbot setup"
fi

sync_runtime_configs

log "Reload systemd units"
sudo /usr/bin/systemctl daemon-reload

if [[ "$HAS_AI_CHATBOT" == true ]]; then
  log "Enable ai chatbot service"
  sudo /usr/bin/systemctl enable "$AI_CHATBOT_SERVICE"
  log "Enable chatbot worker service"
  sudo /usr/bin/systemctl enable "$CHATBOT_WORKER_SERVICE"
fi

if [[ "$HAS_BACKEND" == true ]]; then
  log "Restart backend service"
  sudo /usr/bin/systemctl restart "$BACKEND_SERVICE"
fi

if [[ "$HAS_DETAIL_FRONTEND" == true ]]; then
  log "Restart frontend detail service"
  sudo /usr/bin/systemctl restart "$FRONTEND_SERVICE"
fi

if [[ "$HAS_AI_CHATBOT" == true ]]; then
  log "Restart AI chatbot service"
  sudo /usr/bin/systemctl restart "$AI_CHATBOT_SERVICE"
  log "Restart chatbot worker service"
  sudo /usr/bin/systemctl restart "$CHATBOT_WORKER_SERVICE"
fi

log "Reload nginx"
sudo /usr/bin/systemctl reload nginx

if [[ "$HAS_BACKEND" == true ]]; then
  log "Verify backend service"
  sudo /usr/bin/systemctl is-active --quiet "$BACKEND_SERVICE"
fi

if [[ "$HAS_DETAIL_FRONTEND" == true ]]; then
  log "Verify frontend detail service"
  sudo /usr/bin/systemctl is-active --quiet "$FRONTEND_SERVICE"
fi

if [[ "$HAS_AI_CHATBOT" == true ]]; then
  log "Verify AI chatbot service"
  sudo /usr/bin/systemctl is-active --quiet "$AI_CHATBOT_SERVICE"
  log "Verify chatbot worker service"
  sudo /usr/bin/systemctl is-active --quiet "$CHATBOT_WORKER_SERVICE"
fi

log "Deployment completed"
