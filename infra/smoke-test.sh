#!/usr/bin/env bash

set -Eeuo pipefail

APP_ROOT="/home/ubuntu/apps/S14P21B209"
BACKEND_DIR="${APP_ROOT}/backend"
FRONTEND_DIR="${APP_ROOT}/frontend/bakery-detail-web"
SITE_BASE_URL="http://127.0.0.1"
API_BASE_URL="http://127.0.0.1:8080"
FRONTEND_BASE_URL="http://127.0.0.1:3000"
SMOKE_BAKERY_SLUG="${SMOKE_BAKERY_SLUG:-seongsimdang-bonjeom}"
SMOKE_BAKERY_ID="${SMOKE_BAKERY_ID:-550e8400-e29b-41d4-a716-446655440000}"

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
  curl -sS -o "$body_file" -w "%{http_code}" --max-time 15 "$url"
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
  status="$(http_code "${API_BASE_URL}" "$body_file")"

  case "$status" in
    2*|3*|4*)
      ;;
    *)
      rm -f "$body_file"
      fail "Backend root endpoint returned unexpected status: ${status}"
      ;;
  esac
  rm -f "$body_file"

  log "Check backend current-user contract"
  body_file="$(mktemp)"
  status="$(http_code "${API_BASE_URL}/api/v1/users/me" "$body_file")"

  if [[ "$status" == "200" ]]; then
    if [[ ! -s "$body_file" ]]; then
      rm -f "$body_file"
      fail "/api/v1/users/me returned 200 with empty body"
    fi
    if ! grep -q '{' "$body_file"; then
      rm -f "$body_file"
      fail "/api/v1/users/me returned 200 but not JSON-like content"
    fi
  elif [[ "$status" =~ ^(401|403|404)$ ]]; then
    log "/api/v1/users/me returned ${status}; treating as acceptable unauthenticated response"
  else
    rm -f "$body_file"
    fail "/api/v1/users/me returned unexpected status: ${status}"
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
  status="$(http_code "${SITE_BASE_URL}/" "$body_file")"

  if [[ ! "$status" =~ ^(200|301|302|307|308)$ ]]; then
    rm -f "$body_file"
    fail "Frontend root page returned unexpected status: ${status}"
  fi

  if grep -q "Application error" "$body_file"; then
    rm -f "$body_file"
    fail "Frontend root page rendered Application error"
  fi
  rm -f "$body_file"

  log "Check frontend detail page through nginx"
  body_file="$(mktemp)"
  status="$(http_code "${SITE_BASE_URL}/bakeries/${SMOKE_BAKERY_SLUG}/${SMOKE_BAKERY_ID}" "$body_file")"

  if [[ ! "$status" =~ ^(200|301|302|307|308|404)$ ]]; then
    rm -f "$body_file"
    fail "Frontend detail page returned unexpected status: ${status}"
  fi

  if grep -q "Application error" "$body_file"; then
    rm -f "$body_file"
    fail "Frontend detail page rendered Application error"
  fi
  rm -f "$body_file"

  log "Check frontend service direct response"
  body_file="$(mktemp)"
  status="$(http_code "${FRONTEND_BASE_URL}/" "$body_file")"

  if [[ ! "$status" =~ ^(200|301|302|307|308)$ ]]; then
    rm -f "$body_file"
    fail "Frontend service returned unexpected status: ${status}"
  fi
  rm -f "$body_file"
}

check_backend
check_frontend

log "Runtime smoke tests passed"
