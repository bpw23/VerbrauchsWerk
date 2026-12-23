#!/usr/bin/env bash
set -euo pipefail

log() {
  printf '[migration] %s\n' "$*"
}

die() {
  printf '[migration] ERROR: %s\n' "$*" >&2
  exit 1
}

if [[ "${EUID}" -ne 0 ]]; then
  die "Please run this script as root."
fi

SERVICE="mieterstrom"
APP_DIR="/opt/mieterstrom"
DATA_DIR="/var/lib/mieterstrom"
DB_PATH="$DATA_DIR/mieterstrom.db"
ENV_FILE="/etc/mieterstrom/mieterstrom.env"
ENV_DIR="/etc/mieterstrom"
SERVICE_FILE="/etc/systemd/system/mieterstrom.service"
SUDOERS_FILE="/etc/sudoers.d/mieterstrom-update"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
NEW_USER="verbrauchswerk"
NEW_GROUP="verbrauchswerk"
OLD_USER="$(systemctl show "$SERVICE" -p User --value)"
OLD_GROUP="$(systemctl show "$SERVICE" -p Group --value)"
OLD_USER="${OLD_USER:-mieterstrom}"
OLD_GROUP="${OLD_GROUP:-$OLD_USER}"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$DATA_DIR/backups/migration-$STAMP"

[[ -f "$DB_PATH" ]] || die "Database not found: $DB_PATH"
[[ -f "$ENV_FILE" ]] || die "Environment file not found: $ENV_FILE"
[[ -f "$SCRIPT_DIR/mieterstrom.service" ]] || die "Service template missing in $SCRIPT_DIR"
[[ -f "$SCRIPT_DIR/mieterstrom-update.sudoers" ]] || die "Sudoers template missing in $SCRIPT_DIR"
command -v visudo >/dev/null 2>&1 || die "visudo is missing. Install sudo first."
ENV_DIR_UID="$(stat -c '%u' "$ENV_DIR")"
ENV_DIR_GID="$(stat -c '%g' "$ENV_DIR")"
ENV_DIR_MODE="$(stat -c '%a' "$ENV_DIR")"

systemctl stop "$SERVICE"

rollback() {
  trap - ERR
  log "Migration failed; attempting rollback."
  systemctl stop "$SERVICE" >/dev/null 2>&1 || true
  if [[ -f "$BACKUP_DIR/mieterstrom.service" ]]; then
    cp -a "$BACKUP_DIR/mieterstrom.service" "$SERVICE_FILE" || true
  else
    rm -f "$SERVICE_FILE" || true
  fi
  if [[ -f "$BACKUP_DIR/mieterstrom-update.sudoers" ]]; then
    cp -a "$BACKUP_DIR/mieterstrom-update.sudoers" "$SUDOERS_FILE" || true
  else
    rm -f "$SUDOERS_FILE" || true
  fi
  if [[ -f "$BACKUP_DIR/mieterstrom.env" ]]; then
    cp -a "$BACKUP_DIR/mieterstrom.env" "$ENV_FILE" || true
  fi
  chown "$ENV_DIR_UID:$ENV_DIR_GID" "$ENV_DIR" || true
  chmod "$ENV_DIR_MODE" "$ENV_DIR" || true
  chown -R "$OLD_USER:$OLD_GROUP" "$DATA_DIR" || true
  systemctl daemon-reload || true
  systemctl start "$SERVICE" || true
}

fail() {
  printf '[migration] ERROR: %s\n' "$*" >&2
  rollback
  exit 1
}

trap rollback ERR

install -d -m 0750 "$BACKUP_DIR"
cp -a "$DB_PATH" "$BACKUP_DIR/mieterstrom.db"
if [[ -f "$ENV_FILE" ]]; then
  cp -a "$ENV_FILE" "$BACKUP_DIR/mieterstrom.env"
fi
if [[ -f "$SERVICE_FILE" ]]; then
  cp -a "$SERVICE_FILE" "$BACKUP_DIR/mieterstrom.service"
fi
if [[ -f "$SUDOERS_FILE" ]]; then
  cp -a "$SUDOERS_FILE" "$BACKUP_DIR/mieterstrom-update.sudoers"
fi
if [[ -d "$APP_DIR/backend" ]]; then
  tar --exclude='frontend/node_modules' --exclude='frontend/dist' \
    -czf "$BACKUP_DIR/application.tar.gz" -C "$APP_DIR" backend frontend config deploy
fi
printf '%s\n' "$OLD_USER" > "$BACKUP_DIR/old-user"
printf '%s\n' "$OLD_GROUP" > "$BACKUP_DIR/old-group"

getent group "$NEW_GROUP" >/dev/null || groupadd --system "$NEW_GROUP"
if ! id -u "$NEW_USER" >/dev/null 2>&1; then
  useradd --system --gid "$NEW_GROUP" --home-dir "$APP_DIR" \
    --shell /usr/sbin/nologin "$NEW_USER"
elif [[ "$(id -gn "$NEW_USER")" != "$NEW_GROUP" ]]; then
  usermod -g "$NEW_GROUP" "$NEW_USER"
fi

chown -R "$NEW_USER:$NEW_GROUP" "$DATA_DIR"
install -d -m 0750 -o root -g "$NEW_GROUP" "$ENV_DIR"
if [[ -f "$ENV_FILE" ]]; then
  chown "root:$NEW_GROUP" "$ENV_FILE"
  chmod 0640 "$ENV_FILE"
fi
install -m 0644 "$SCRIPT_DIR/mieterstrom.service" "$SERVICE_FILE"
install -m 0440 "$SCRIPT_DIR/mieterstrom-update.sudoers" "$SUDOERS_FILE"
visudo -cf "$SUDOERS_FILE"
install -d /opt/mieterstrom-source

systemctl daemon-reload
systemctl start "$SERVICE"
systemctl is-active --quiet "$SERVICE" || fail "Service did not become active."
[[ "$(systemctl show "$SERVICE" -p User --value)" == "$NEW_USER" ]] || \
  fail "Service is not running as $NEW_USER."
[[ "$(systemctl show "$SERVICE" -p Group --value)" == "$NEW_GROUP" ]] || \
  fail "Service group is not $NEW_GROUP."
sudo -u "$NEW_USER" test -r "$ENV_FILE"
sudo -u "$NEW_USER" test -w "$DATA_DIR"

trap - ERR
log "Migration completed. Backup: $BACKUP_DIR"
log "Old user $OLD_USER was not deleted."
