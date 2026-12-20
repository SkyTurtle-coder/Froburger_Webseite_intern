#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

release="${1:?Release required}"
[[ "$release" =~ ^avf-account-delete-[0-9]{8}-[0-9]{6}-[a-f0-9]{8}$ ]]
app=/srv/avf-intern/app
backup=/srv/avf-intern/backups/$release
patch_file=/tmp/$release/account-delete.patch

django() {
    sudo systemd-run --quiet --wait --pipe --collect \
        --property=User=avfapp --property=Group=avfapp \
        --property=WorkingDirectory="$app" \
        --property=EnvironmentFile=/etc/avf-intern/avf-intern.env \
        /srv/avf-intern/venv/bin/python manage.py "$@"
}

apply_patch() {
    sudo git -c safe.directory="$app" -C "$app" apply "$@" "$patch_file"
}

sudo systemctl is-active --quiet avf-intern
if ! apply_patch --reverse --check 2>/dev/null; then
    apply_patch --check
    sudo install -d -m 700 "$backup"
    sudo install -m 600 "$patch_file" "$backup/account-delete.patch"
    apply_patch
fi

django check
django migrate documents --noinput
django migrate forum --noinput
sudo systemctl restart avf-intern
curl --fail --silent --show-error --retry 5 --retry-connrefused --retry-delay 2 \
    --max-time 10 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' \
    http://127.0.0.1:8010/healthz/
