#!/bin/sh
set -eu
cd /opt/gektor
docker compose up -d --build
curl --retry 12 --retry-all-errors --retry-delay 1 -fsS http://127.0.0.1:8539/ >/dev/null
install -m644 deploy/gektor.conf /etc/nginx/conf.d/
install -m644 deploy/gektor-renew.* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now gektor-renew.timer
nginx -t
systemctl reload nginx
