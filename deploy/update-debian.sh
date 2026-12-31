#!/usr/bin/env bash
set -euo pipefail

# Box-drawing helper for information and prompts; wraps long lines.
box() {
  local w=60
  local text="$1"
  local fill chunk
  printf -v fill '%*s' "$((w + 2))" ''
  fill="${fill// /─}"
  printf '┌%s┐\n' "$fill"
  while (( ${#text} > w )); do
    chunk="${text:0:w}"
    if [[ "$chunk" == *" "* ]]; then
      chunk="${chunk% *}"
    fi
    printf '│ %-*s │\n' "$w" "$chunk"
    text="${text#"$chunk"}"
    text="${text# }"
  done
  if [[ -n "$text" ]]; then
    printf '│ %-*s │\n' "$w" "$text"
  fi
  printf '└%s┘\n' "$fill"
}

box_err() {
  box "$@" >&2
}

progress() {
  printf 'UPDATE_PROGRESS|%s|%s|%s\n' "$1" "$(date -Iseconds)" "$2"
}

PACKAGE_MODE=""
CREATE_BACKUP=true
while [[ $# -gt 0 ]]; do
  case "$1" in
    --app-only|--full)
      if [[ -n "$PACKAGE_MODE" ]]; then
        box_err "Usage: $0 [--app-only|--full] [--no-backup]"
        exit 2
      fi
      PACKAGE_MODE="${1#--}"
      ;;
    --no-backup)
      CREATE_BACKUP=false
      ;;
    *)
      box_err "Usage: $0 [--app-only|--full] [--no-backup]"
      exit 2
      ;;
  esac
  shift
done

if [[ "${EUID}" -ne 0 ]]; then
  box_err "Please run with sudo or as root."
  exit 1
fi

APP_DIR="/opt/mieterstrom"
WEB_DIR="/var/www/mieterstrom"
DB_PATH="/var/lib/mieterstrom/mieterstrom.db"
REPOSITORY_URL="https://github.com/bpw23/mieterstrom.git"
SOURCE_FALLBACK="/opt/mieterstrom-source"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ ! -d "$APP_DIR/backend" || ! -d "$APP_DIR/frontend" || ! -f "$DB_PATH" ]]; then
  box_err "No complete existing installation with database found. This script is for updates, not for new installations."
  exit 1
fi

progress 5 "Update wird vorbereitet..."
if [[ "$CREATE_BACKUP" == true ]]; then
  progress 10 "Sicherungskopien werden erstellt"
  BACKUP_DIR="/var/lib/mieterstrom/backups"
  BACKUP_TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
  APP_BACKUP="$BACKUP_DIR/application-$BACKUP_TIMESTAMP.tar.gz"
  DB_BACKUP="$BACKUP_DIR/database-$BACKUP_TIMESTAMP.db"
  install -d -m 0750 "$BACKUP_DIR"

  box "Creating application backup ..."
  APP_BACKUP_PATHS=(backend frontend config deploy)
  if [[ -f "$APP_DIR/version.txt" ]]; then
    APP_BACKUP_PATHS+=(version.txt)
  fi
  if [[ -f "$APP_DIR/migration.py" ]]; then
    APP_BACKUP_PATHS+=(migration.py)
  fi
  tar --exclude='frontend/node_modules' --exclude='frontend/dist' -czf "$APP_BACKUP" -C "$APP_DIR" "${APP_BACKUP_PATHS[@]}"

  box "Creating database backup ..."
  if ! python3 - "$DB_PATH" "$DB_BACKUP" <<'PY'
import sqlite3
import sys

source = sqlite3.connect(sys.argv[1], timeout=30)
target = sqlite3.connect(sys.argv[2], timeout=30)
try:
    source.backup(target)
    target.commit()
finally:
    target.close()
    source.close()
PY
  then
    rm -f "$DB_BACKUP"
    box_err "Database backup failed. Update aborted!"
    exit 1
  fi
  box "Backups created: $APP_BACKUP and $DB_BACKUP"
else
  progress 10 "Sicherungskopien werden übersprungen..."
  box "Backups will not be created."
fi

progress 20 "Quellcode wird von github heruntergeladen..."
if git -C "$SCRIPT_DIR/.." rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  REPO_DIR="$(git -C "$SCRIPT_DIR/.." rev-parse --show-toplevel)"
elif git -C "$APP_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  REPO_DIR="$APP_DIR"
else
  REPO_DIR="$SOURCE_FALLBACK"
  if [[ ! -d "$REPO_DIR/.git" ]]; then
    if [[ -e "$REPO_DIR" ]]; then
      box_err "$REPO_DIR exists but is not a git checkout."
      exit 1
    fi
    git clone "$REPOSITORY_URL" "$REPO_DIR"
  fi
fi

box "Fetching source code from $REPO_DIR ..."
# Fetch only; never merge into a productive checkout with local changes.
git -C "$REPO_DIR" fetch origin main

if [[ -z "$PACKAGE_MODE" ]]; then
  box "Update all side packages (Python and npm dependencies)? [y/N]"
  read -r UPDATE_PACKAGES
  if [[ "$UPDATE_PACKAGES" =~ ^[yYjJ]$ ]]; then
    PACKAGE_MODE="full"
  else
    PACKAGE_MODE="app-only"
  fi
fi

if [[ "$PACKAGE_MODE" == "full" ]]; then
  if [[ ! -x "$APP_DIR/venv/bin/python" ]]; then
    python3 -m venv "$APP_DIR/venv"
  fi
else
  if [[ ! -x "$APP_DIR/venv/bin/python" ]]; then
    box_err "The existing Python environment at $APP_DIR/venv is missing. Run the update with 'y' to install the dependencies."
    exit 1
  fi
  box "Python dependencies will not be updated."
fi

progress 40 "Anwendungsdateien werden kopiert..."
# Copy only versioned app files from the fetched commit, without touching the worktree.
git -C "$REPO_DIR" archive FETCH_HEAD backend frontend config deploy | tar -x -C "$APP_DIR"
if git -C "$REPO_DIR" cat-file -e FETCH_HEAD:version.txt 2>/dev/null; then
  git -C "$REPO_DIR" show FETCH_HEAD:version.txt > "$APP_DIR/version.txt"
fi
install -d "$APP_DIR/config"
chown -R root:root "$APP_DIR/backend" "$APP_DIR/frontend" "$APP_DIR/config" "$APP_DIR/deploy"

if [[ "$PACKAGE_MODE" == "full" ]]; then
  progress 50 "Python-Abhängigkeiten werden aktualisiert... (Längere Dauer möglich)"
  umask 0022
  "$APP_DIR/venv/bin/pip" install --upgrade -r "$APP_DIR/backend/requirements.txt"
  chmod -R a+rX "$APP_DIR/venv"
else
  progress 50 "Python-Abhängigkeiten werden übersprungen..."
fi

MIGRATION_SCRIPT=""
for candidate in "$APP_DIR/migration.py" "$APP_DIR/backend/migration.py" "$APP_DIR/deploy/migration.py"; do
  if [[ -f "$candidate" ]]; then
    MIGRATION_SCRIPT="$candidate"
    break
  fi
done

progress 55 "Migration..."
if [[ -n "$MIGRATION_SCRIPT" ]]; then
  box "Running database migration: $MIGRATION_SCRIPT"
  (
    cd "$APP_DIR/backend"
    export DATABASE_URL="sqlite:///$DB_PATH"
    "$APP_DIR/venv/bin/python" -c 'from app.database import initialize_database; initialize_database()'
    "$APP_DIR/venv/bin/python" "$MIGRATION_SCRIPT" "$DB_PATH"
  )
else
  box "No migration.py found; database migration skipped."
fi

NPM_CACHE_DIR="$(mktemp -d)"
trap 'rm -rf "$NPM_CACHE_DIR"' EXIT
pushd "$APP_DIR/frontend" >/dev/null
if [[ "$PACKAGE_MODE" == "full" ]]; then
  progress 60 "npm-Abhängigkeiten werden aktualisiert... (Längere Dauer möglich)"
  HOME="$NPM_CACHE_DIR" npm_config_cache="$NPM_CACHE_DIR" npm update
else
  progress 60 "npm-Abhängigkeiten werden übersprungen"
  if [[ ! -d node_modules ]]; then
    box_err "node_modules is missing in the frontend. Run the update with 'y' to install the npm dependencies."
    exit 1
  fi
  box "npm dependencies will not be updated."
fi
progress 70 "Frontend wird erstellt... (Längere Dauer möglich)"
HOME="$NPM_CACHE_DIR" npm_config_cache="$NPM_CACHE_DIR" npm run build
popd >/dev/null

progress 80 "Frontend-Dateien werden veröffentlicht..."
rm -rf "$WEB_DIR/assets"
cp -a "$APP_DIR/frontend/dist/." "$WEB_DIR/"
chown -R root:root "$WEB_DIR"
# nginx runs as www-data and must not inherit the backend's restrictive umask.
chmod -R a+rX "$WEB_DIR"

progress 90 "Backend-Dienst wird neu gestartet... (Längere Dauer möglich)"
box "Restarting backend service mieterstrom ..."
if ! systemctl restart mieterstrom; then
  box_err "ERROR: The backend service could not be restarted. Please check 'systemctl status mieterstrom'."
  exit 1
fi
if ! systemctl is-active --quiet mieterstrom; then
  box_err "ERROR: The backend service is not active after the restart. Please check 'systemctl status mieterstrom'."
  exit 1
fi
box "Service mieterstrom: restarted and active."

progress 95 "nginx wird neu gestartet..."
box "Restarting nginx ..."
if ! systemctl restart nginx; then
  box_err "ERROR: nginx could not be restarted. Please check 'systemctl status nginx'."
  exit 1
fi
if ! systemctl is-active --quiet nginx; then
  box_err "ERROR: nginx is not active after the restart. Please check 'systemctl status nginx'."
  exit 1
fi
box "Service nginx: restarted and active."

progress 100 "Update abgeschlossen"
box "Update completed ($PACKAGE_MODE). Backend service mieterstrom and nginx were restarted and verified; frontend files were updated; database migrations were applied when present."
box "Please note: The application restart may take a few minutes. Wait before opening the portal."
