#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Bitte mit sudo oder als root ausführen." >&2
  exit 1
fi

APP_DIR="/opt/mieterstrom"
WEB_DIR="/var/www/mieterstrom"
DB_PATH="/var/lib/mieterstrom/mieterstrom.db"
REPOSITORY_URL="https://github.com/bpw23/mieterstrom.git"
SOURCE_FALLBACK="/opt/mieterstrom-source"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ ! -d "$APP_DIR/backend" || ! -d "$APP_DIR/frontend" || ! -f "$DB_PATH" ]]; then
  echo "Keine vollständige bestehende Installation mit Datenbank gefunden. Dieses Skript ist für Updates nicht für Neuinstallationen." >&2
  exit 1
fi

if git -C "$SCRIPT_DIR/.." rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  REPO_DIR="$(git -C "$SCRIPT_DIR/.." rev-parse --show-toplevel)"
elif git -C "$APP_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  REPO_DIR="$APP_DIR"
else
  REPO_DIR="$SOURCE_FALLBACK"
  if [[ ! -d "$REPO_DIR/.git" ]]; then
    if [[ -e "$REPO_DIR" ]]; then
      echo "$REPO_DIR existiert, ist aber kein Git-Checkout." >&2
      exit 1
    fi
    git clone "$REPOSITORY_URL" "$REPO_DIR"
  fi
fi

echo "Aktualisiere den Quellcode aus $REPO_DIR ..."
git -C "$REPO_DIR" pull --ff-only

read -rp "Auch alle Side-Packages (Python- und npm-Abhängigkeiten) aktualisieren? [j/N]: " UPDATE_PACKAGES
if [[ "$UPDATE_PACKAGES" =~ ^[jJ]$ ]]; then
  PACKAGE_MODE="vollständig"
else
  PACKAGE_MODE="nur App"
fi

if [[ ! -x "$APP_DIR/venv/bin/python" ]]; then
  python3 -m venv "$APP_DIR/venv"
fi

PIP_ARGS=(install)
if [[ "$PACKAGE_MODE" == "vollständig" ]]; then
  PIP_ARGS+=(--upgrade)
fi
PIP_ARGS+=(-r "$APP_DIR/backend/requirements.txt")

# Nur versionierte App-Dateien kopieren, keine node_modules oder lokalen Build-Artefakte.
git -C "$REPO_DIR" archive HEAD backend frontend config deploy | tar -x -C "$APP_DIR"
install -d "$APP_DIR/config"
chown -R root:root "$APP_DIR/backend" "$APP_DIR/frontend" "$APP_DIR/config" "$APP_DIR/deploy"

"$APP_DIR/venv/bin/pip" "${PIP_ARGS[@]}"
pushd "$APP_DIR/frontend" >/dev/null
if [[ "$PACKAGE_MODE" == "vollständig" ]]; then
  npm update
else
  npm install
fi
npm run build
popd >/dev/null

rm -rf "$WEB_DIR/assets"
cp -a "$APP_DIR/frontend/dist/." "$WEB_DIR/"
chown -R root:root "$WEB_DIR"

if systemctl restart mieterstrom; then
  echo "Das Backend wurde neu gestartet; die Frontend-Dateien wurden aktualisiert."
else
  echo "Warnung: Der Backend-Dienst konnte nicht neu gestartet werden. Bitte systemctl status mieterstrom prüfen." >&2
fi

echo "Update abgeschlossen ($PACKAGE_MODE). Die Datenbank wurde nicht verändert."
echo "Falls der Server weiterhin alte Inhalte ausliefert, Nginx mit 'systemctl reload nginx' neu laden; bei System- oder Kernelupdates ist gegebenenfalls ein Server-Neustart erforderlich."
