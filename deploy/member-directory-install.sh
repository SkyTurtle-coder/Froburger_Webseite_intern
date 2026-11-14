#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release="${1:?Release fehlt}"
expected_hash="${2:?Pruefsumme fehlt}"
[[ "$release" =~ ^avf-members-[0-9]{8}-[0-9]{6}$ ]]
[[ "$expected_hash" =~ ^[a-f0-9]{64}$ ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
patch_file=$stage/member-directory.patch
files=(accounts/views.py static/css/app.css templates/accounts/member_directory.html templates/accounts/profile_detail.html)
printf '%s  %s\n' "$expected_hash" "$patch_file" | sha256sum --check --status
command -v git >/dev/null
sudo test -f "$app/manage.py"
sudo test -f /etc/avf-intern/avf-intern.env
sudo systemctl is-active --quiet avf-intern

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
healthcheck() {
    local result
    for attempt in 1 2 3 4 5; do
        result=$(curl --silent --show-error --max-time 10 --header 'X-Forwarded-Proto: https' \
            --header 'Host: intern.avfroburger.ch' http://127.0.0.1:8010/healthz/) || result=''
        if [[ "$result" = '{"status": "ok"}' ]]; then return 0; fi
        sleep 2
    done
    return 1
}

if apply_patch --reverse --check 2>/dev/null; then
    printf 'Diese Aenderung ist bereits installiert.\n'
    exit 0
fi
# Refuse conflicting server changes; do not overwrite entire shared files.
apply_patch --check
django check
sudo test ! -e "$backup"
sudo install -d -m 700 "$backup"
sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${files[@]}"
sudo test -s "$backup/code-before.tar.gz"

rollback() {
    result=$?
    trap - ERR
    set +e
    printf 'Deployment fehlgeschlagen. Stelle Backup %s wieder her.\n' "$backup" >&2
    sudo systemctl stop avf-intern
    sudo tar -xzf "$backup/code-before.tar.gz" -C "$app"
    django collectstatic --noinput
    sudo systemctl start avf-intern
    if ! healthcheck; then
        printf 'Wiederherstellung bitte pruefen: sudo systemctl status avf-intern\n' >&2
    fi
    exit "$result"
}
trap rollback ERR
sudo systemctl stop avf-intern
apply_patch
for file in "${files[@]}"; do
    sudo chown avfapp:avfapp "$app/$file"
    sudo chmod 644 "$app/$file"
done
django check
django shell -c 'from accounts.models import Profile; from accounts.views import UserCreateView, MemberCsvImportView, AdminPasswordResetView; from unittest.mock import patch; p=Profile(); roles=("ADMIN",); checks=(UserCreateView,MemberCsvImportView,AdminPasswordResetView); assert all(c.required_roles == roles for c in checks); exec("for role in (None, \"WEB_X\", \"ADMIN\"):\n with patch.object(Profile, \"has_role\", side_effect=lambda requested: requested == role):\n  assert p.can_manage_roles() == (role == \"ADMIN\")")'
django collectstatic --noinput
sudo systemctl start avf-intern
healthcheck
sudo systemctl is-active --quiet avf-intern
trap - ERR
printf 'Mitgliederliste installiert. Backup: %s\n' "$backup"
