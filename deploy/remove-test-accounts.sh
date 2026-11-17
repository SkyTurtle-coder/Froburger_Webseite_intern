#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release=${1:?}
[[ "$release" =~ ^avf-remove-tests-[0-9]{8}-[0-9]{6}$ ]]
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
sudo systemctl is-active --quiet avf-intern
sudo install -d -m 700 "$backup"
sudo systemctl stop avf-intern
trap 'sudo systemctl start avf-intern' EXIT
sudo sh -c 'umask 077; mariadb-dump --single-transaction avf_intern > "$1"' sh "$backup/database.sql"
sudo test -s "$backup/database.sql"
# Run with the service account and its actual production settings.
sudo systemd-run --quiet --wait --pipe --collect \
  --property=User=avfapp --property=Group=avfapp \
  --property=WorkingDirectory=/srv/avf-intern/app \
  --property=EnvironmentFile=/etc/avf-intern/avf-intern.env \
  /srv/avf-intern/venv/bin/python manage.py shell -c "exec(open('$stage/remove-test-accounts.py').read())"
sudo systemctl start avf-intern
sudo systemctl is-active --quiet avf-intern
trap - EXIT
printf 'Bereinigung erfolgreich. Datenbank-Backup: %s/database.sql\n' "$backup"
