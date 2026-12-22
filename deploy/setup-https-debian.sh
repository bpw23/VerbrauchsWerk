#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run this script as root or with sudo." >&2
  exit 1
fi

NGINX_SITE="/etc/nginx/sites-available/mieterstrom"
WEB_DIR="/var/www/mieterstrom"

box() {
  local message="$1"
  local width=$((${#message} + 2))
  local border
  border=$(printf '%*s' "$width" '' | tr ' ' '-')
  printf '+%s+\n' "$border"
  printf '| %s |\n' "$message"
  printf '+%s+\n' "$border"
}

box "VerbrauchsWerk HTTPS setup"
box "A valid public domain and an email address are required."
read -rp "Domain name: " DOMAIN
read -rp "Certificate email: " CERTIFICATE_EMAIL

if [[ -z "$DOMAIN" || -z "$CERTIFICATE_EMAIL" ]]; then
  box "Domain and email must not be empty."
  exit 1
fi
if [[ ! -f "$NGINX_SITE" || ! -d "$WEB_DIR" ]]; then
  box "The existing Nginx site or web directory was not found."
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y certbot

box "Requesting a Let's Encrypt certificate for $DOMAIN"
certbot certonly --webroot -w "$WEB_DIR" -d "$DOMAIN" \
  --non-interactive --agree-tos -m "$CERTIFICATE_EMAIL"

BACKUP="${NGINX_SITE}.before-https-$(date +%Y%m%d-%H%M%S)"
cp -a "$NGINX_SITE" "$BACKUP"
restore_config() {
  cp -a "$BACKUP" "$NGINX_SITE"
}
trap restore_config ERR

cat > "$NGINX_SITE" <<EOF
server {
    listen 80;
    listen [::]:80;
    server_name $DOMAIN;
    return 301 https://\$host\$request_uri;
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name $DOMAIN;

    ssl_certificate /etc/letsencrypt/live/$DOMAIN/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$DOMAIN/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    root $WEB_DIR;
    index index.html;

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    location / {
        try_files \$uri \$uri/ /index.html;
    }
}
EOF

ln -sfn "$NGINX_SITE" /etc/nginx/sites-enabled/mieterstrom
nginx -t
systemctl reload nginx
trap - ERR

box "HTTPS is active at https://$DOMAIN"
box "The original Nginx configuration was saved as $BACKUP"
