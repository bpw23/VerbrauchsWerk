#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Bitte mit sudo oder als root ausführen." >&2
  exit 1
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="/opt/mieterstrom"
WEB_DIR="/var/www/mieterstrom"

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  ca-certificates nginx nodejs npm openssl python3 python3-pip python3-venv
NODE_MAJOR="$(node --version | sed 's/^v//' | cut -d. -f1)"
if [[ "$NODE_MAJOR" -lt 18 ]]; then
  echo "Node.js 18 oder neuer wird benötigt (installiert: $(node --version)). Bitte Debian 12+ verwenden." >&2
  exit 1
fi

if ! id mieterstrom >/dev/null 2>&1; then
  useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin mieterstrom
fi
install -d -o mieterstrom -g mieterstrom /var/lib/mieterstrom
install -d -m 0750 /etc/mieterstrom
install -d "$APP_DIR" "$WEB_DIR"

cp -a "$SCRIPT_DIR/backend" "$APP_DIR/"
cp -a "$SCRIPT_DIR/frontend" "$APP_DIR/"
install -d "$APP_DIR/config"
cp -a "$SCRIPT_DIR/config/." "$APP_DIR/config/"
install -d "$APP_DIR/deploy"
install -m 0755 "$SCRIPT_DIR/deploy/update-debian.sh" "$APP_DIR/deploy/update-debian.sh"
chown -R root:root "$APP_DIR/backend" "$APP_DIR/frontend" "$APP_DIR/config" "$APP_DIR/deploy"

python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade pip
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/backend/requirements.txt"

if [[ ! -f /etc/mieterstrom/mieterstrom.env ]]; then
  SECRET_KEY="$(openssl rand -hex 32)"
  printf 'SECRET_KEY=%s\nDATABASE_URL=sqlite:////var/lib/mieterstrom/mieterstrom.db\nTOKEN_EXPIRE_MINUTES=720\n' \
    "$SECRET_KEY" > /etc/mieterstrom/mieterstrom.env
  chmod 0640 /etc/mieterstrom/mieterstrom.env
  chown root:mieterstrom /etc/mieterstrom/mieterstrom.env
fi

pushd "$APP_DIR/frontend" >/dev/null
npm install
npm run build
popd >/dev/null
rm -rf "$WEB_DIR/assets"
cp -a "$APP_DIR/frontend/dist/." "$WEB_DIR/"
chown -R root:root "$WEB_DIR"

install -m 0644 "$SCRIPT_DIR/deploy/mieterstrom.service" /etc/systemd/system/mieterstrom.service
install -m 0644 "$SCRIPT_DIR/deploy/mieterstrom.nginx" /etc/nginx/sites-available/mieterstrom
ln -sfn /etc/nginx/sites-available/mieterstrom /etc/nginx/sites-enabled/mieterstrom
rm -f /etc/nginx/sites-enabled/default

echo "Ersten Admin-Zugang anlegen"
read -rp "Admin-Benutzername [admin]: " ADMIN_USERNAME
ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"
read -rsp "Admin-Passwort (mind. 12 Zeichen): " ADMIN_PASSWORD
echo
if [[ "${#ADMIN_PASSWORD}" -lt 12 ]]; then
  echo "Das Passwort muss mindestens 12 Zeichen lang sein." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1091
source /etc/mieterstrom/mieterstrom.env
set +a
cd "$APP_DIR/backend"
runuser -u mieterstrom -- env \
  DATABASE_URL="$DATABASE_URL" SECRET_KEY="$SECRET_KEY" \
  ADMIN_USERNAME="$ADMIN_USERNAME" ADMIN_PASSWORD="$ADMIN_PASSWORD" \
  "$APP_DIR/venv/bin/python" -m app.cli create-admin
unset ADMIN_PASSWORD

systemctl daemon-reload
systemctl enable --now mieterstrom
nginx -t
systemctl reload nginx

echo "Installation abgeschlossen. Öffne http://<server-ip>/ und melde dich mit dem Admin-Zugang an."
