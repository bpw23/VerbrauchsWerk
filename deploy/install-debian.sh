#!/usr/bin/env bash
set -euo pipefail

# ASCII-only box helper for information and prompts; wraps long lines.
box() {
  local w=60
  local text="$1"
  local bar chunk
  printf -v bar '%*s' "$((w + 2))" ''
  bar="+${bar// /-}+"
  printf '%s\n' "$bar"
  while (( ${#text} > w )); do
    chunk="${text:0:w}"
    if [[ "$chunk" == *" "* ]]; then
      chunk="${chunk% *}"
    fi
    printf '| %-*s |\n' "$w" "$chunk"
    text="${text#"$chunk"}"
    text="${text# }"
  done
  if [[ -n "$text" ]]; then
    printf '| %-*s |\n' "$w" "$text"
  fi
  printf '%s\n' "$bar"
}

box_err() {
  box "$@" >&2
}

if [[ "${EUID}" -ne 0 ]]; then
  box_err "Please run with sudo or as root."
  exit 1
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="/opt/mieterstrom"
WEB_DIR="/var/www/mieterstrom"

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  ca-certificates nginx nodejs npm openssl python3 python3-pip python3-venv sudo
NODE_MAJOR="$(node --version | sed 's/^v//' | cut -d. -f1)"
if [[ "$NODE_MAJOR" -lt 18 ]]; then
  box_err "Node.js 18 or newer is required (installed: $(node --version)). Please use Debian 12+."
  exit 1
fi

if ! getent group verbrauchswerk >/dev/null; then
  groupadd --system verbrauchswerk
fi
if ! id verbrauchswerk >/dev/null 2>&1; then
  useradd --system --gid verbrauchswerk --home-dir "$APP_DIR" --shell /usr/sbin/nologin verbrauchswerk
elif [[ "$(id -gn verbrauchswerk)" != "verbrauchswerk" ]]; then
  usermod -g verbrauchswerk verbrauchswerk
fi
install -d -o verbrauchswerk -g verbrauchswerk /var/lib/mieterstrom
install -d -m 0750 -o root -g verbrauchswerk /etc/mieterstrom
install -d "$APP_DIR" "$WEB_DIR"

cp -a "$SCRIPT_DIR/backend" "$APP_DIR/"
cp -a "$SCRIPT_DIR/frontend" "$APP_DIR/"
if [[ -f "$SCRIPT_DIR/version.txt" ]]; then
  install -m 0644 "$SCRIPT_DIR/version.txt" "$APP_DIR/version.txt"
fi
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
  chown root:verbrauchswerk /etc/mieterstrom/mieterstrom.env
fi

pushd "$APP_DIR/frontend" >/dev/null
npm install
npm run build
popd >/dev/null
rm -rf "$WEB_DIR/assets"
cp -a "$APP_DIR/frontend/dist/." "$WEB_DIR/"
chown -R root:root "$WEB_DIR"
# nginx runs as www-data and must be able to read the published files.
chmod -R a+rX "$WEB_DIR"

install -m 0644 "$SCRIPT_DIR/deploy/mieterstrom.service" /etc/systemd/system/mieterstrom.service
install -m 0440 "$SCRIPT_DIR/deploy/mieterstrom-update.sudoers" /etc/sudoers.d/mieterstrom-update
visudo -cf /etc/sudoers.d/mieterstrom-update
install -m 0644 "$SCRIPT_DIR/deploy/mieterstrom.nginx" /etc/nginx/sites-available/mieterstrom
ln -sfn /etc/nginx/sites-available/mieterstrom /etc/nginx/sites-enabled/mieterstrom
rm -f /etc/nginx/sites-enabled/default

box "Create the first admin account"
box "Admin username [admin]:"
read -r ADMIN_USERNAME
ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"
box "Choose an admin password (min. 12 characters)"
box "Admin password:"
read -rs ADMIN_PASSWORD
echo
if [[ "${#ADMIN_PASSWORD}" -lt 12 ]]; then
  box_err "The password must be at least 12 characters long."
  exit 1
fi

set -a
# shellcheck disable=SC1091
source /etc/mieterstrom/mieterstrom.env
set +a
cd "$APP_DIR/backend"
runuser -u verbrauchswerk -- env \
  DATABASE_URL="$DATABASE_URL" SECRET_KEY="$SECRET_KEY" \
  ADMIN_USERNAME="$ADMIN_USERNAME" ADMIN_PASSWORD="$ADMIN_PASSWORD" \
  "$APP_DIR/venv/bin/python" -m app.cli create-admin
unset ADMIN_PASSWORD

systemctl daemon-reload
systemctl enable --now mieterstrom
nginx -t
systemctl reload nginx

box "Installation completed. Open the application in your browser and log in with the admin account."
box "Configure HTTPS for the live camera preview; HTTP uses native image capture."
