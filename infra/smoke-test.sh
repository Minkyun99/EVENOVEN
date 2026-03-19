#!/usr/bin/env bash

set -Eeuo pipefail

APP_ROOT="/home/ubuntu/apps/S14P21B209"
BACKEND_DIR="${APP_ROOT}/backend"
FRONTEND_DIR="${APP_ROOT}/frontend"
DETAIL_FRONTEND_DIR="${FRONTEND_DIR}/bakery-detail-web"
SITE_BASE_URL="${SMOKE_SITE_BASE_URL:-https://j14b209.p.ssafy.io}"
API_BASE_URL="http://127.0.0.1:8080"
SMOKE_FRONTEND_PATH="${SMOKE_FRONTEND_PATH:-/search}"
DETAIL_FRONTEND_BASE_URL="http://127.0.0.1:3000"
SMOKE_DETAIL_PATH="${SMOKE_DETAIL_PATH:-/bakeries/seongsimdang-bonjeom/550e8400-e29b-41d4-a716-446655440000}"

log() {
  printf '[smoke] %s\n' "$1"
}

fail() {
  printf '[smoke] %s\n' "$1" >&2
  exit 1
}

http_code() {
  local url="$1"
  local body_file="$2"
  local status
  if status="$(curl -sS -o "$body_file" -w "%{http_code}" --max-time 15 "$url" 2>/dev/null)"; then
    printf '%s' "$status"
  else
    : > "$body_file"
    printf '000'
  fi
}

wait_for_status() {
  local url="$1"
  local expected_regex="$2"
  local body_file="$3"
  local description="$4"
  local attempts="${5:-12}"
  local delay="${6:-2}"
  local status=""

  for attempt in $(seq 1 "$attempts"); do
    status="$(http_code "$url" "$body_file")"
    if [[ "$status" =~ $expected_regex ]]; then
      printf '%s' "$status"
      return 0
    fi

    log "${description} not ready yet (attempt ${attempt}/${attempts}, status=${status})"
    sleep "$delay"
  done

  printf '%s' "$status"
  return 1
}

check_backend() {
  if [[ ! -d "$BACKEND_DIR" || ! -f "${BACKEND_DIR}/pom.xml" ]]; then
    log "Backend not present on this branch, skipping backend smoke tests"
    return
  fi

  log "Check backend root endpoint"
  local status
  local body_file
  body_file="$(mktemp)"
  if ! status="$(wait_for_status "${API_BASE_URL}" '^(2|3|4)[0-9][0-9]$' "$body_file" "Backend root endpoint")"; then
    rm -f "$body_file"
    fail "Backend root endpoint returned unexpected status: ${status}"
  fi
  rm -f "$body_file"

  log "Check backend bakery list endpoint"
  body_file="$(mktemp)"
  if ! status="$(wait_for_status "${API_BASE_URL}/api/v1/bakeries" '^(200|401|403|404)$' "$body_file" "/api/v1/bakeries")"; then
    rm -f "$body_file"
    fail "/api/v1/bakeries returned unexpected status: ${status}"
  fi
  rm -f "$body_file"
}

check_frontend() {
  if [[ ! -d "$FRONTEND_DIR" || ! -f "${FRONTEND_DIR}/package.json" ]]; then
    log "Frontend not present on this branch, skipping frontend smoke tests"
    return
  fi

  log "Check frontend root page through nginx"
  local status
  local body_file
  body_file="$(mktemp)"
  if ! status="$(wait_for_status "${SITE_BASE_URL}/" '^(200|301|302|307|308)$' "$body_file" "Frontend root page")"; then
    rm -f "$body_file"
    fail "Frontend root page returned unexpected status: ${status}"
  fi

  if grep -q "Application error" "$body_file"; then
    rm -f "$body_file"
    fail "Frontend root page rendered Application error"
  fi
  rm -f "$body_file"

  log "Check frontend SPA route through nginx"
  body_file="$(mktemp)"
  if ! status="$(wait_for_status "${SITE_BASE_URL}${SMOKE_FRONTEND_PATH}" '^(200|301|302|307|308)$' "$body_file" "Frontend SPA route")"; then
    rm -f "$body_file"
    fail "Frontend SPA route returned unexpected status: ${status}"
  fi

  if grep -q "Application error" "$body_file"; then
    rm -f "$body_file"
    fail "Frontend SPA route rendered Application error"
  fi
  rm -f "$body_file"

}

check_detail_frontend() {
  if [[ ! -d "$DETAIL_FRONTEND_DIR" || ! -f "${DETAIL_FRONTEND_DIR}/package.json" ]]; then
    log "Detail frontend not present on this branch, skipping detail frontend smoke tests"
    return
  fi

  log "Check detail frontend direct service"
  local status
  local body_file
  body_file="$(mktemp)"
  if ! status="$(wait_for_status "${DETAIL_FRONTEND_BASE_URL}/" '^(200|301|302|307|308)$' "$body_file" "Detail frontend direct service")"; then
    rm -f "$body_file"
    fail "Detail frontend direct service returned unexpected status: ${status}"
  fi
  rm -f "$body_file"

  log "Check detail frontend route through nginx"
  body_file="$(mktemp)"
  if ! status="$(wait_for_status "${SITE_BASE_URL}${SMOKE_DETAIL_PATH}" '^(200|404)$' "$body_file" "Detail frontend route")"; then
    rm -f "$body_file"
    fail "Detail frontend route returned unexpected status: ${status}"
  fi

  if grep -q "Application error" "$body_file"; then
    rm -f "$body_file"
    fail "Detail frontend route rendered Application error"
  fi
  rm -f "$body_file"
}

check_backend
check_frontend
check_detail_frontend

log "Runtime smoke tests passed"
