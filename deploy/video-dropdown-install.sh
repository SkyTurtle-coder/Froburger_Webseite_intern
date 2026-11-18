#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release="${1:?Release fehlt}"
expected_hash="${2:?Pruefsumme fehlt}"
[[ "$release" =~ ^avf-video-dropdown-[0-9]{8}-[0-9]{6}$ ]]
[[ "$expected_hash" =~ ^[a-f0-9]{64}$ ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
patch_file=$stage/video-dropdown.patch
files=(templates/registration/help.html static/css/app.css static/js/help.js)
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
django shell -c 'from django.db.migrations.recorder import MigrationRecorder; from accounts.help_contact import HelpContactForm; assert MigrationRecorder.Migration.objects.filter(app="accounts", name="0017_help_contact_limit").exists(), "Zuerst Kontaktformular inkl. Migration 0017 deployen"'
sudo test -r /srv/avf-intern/media/public/help-videos/konto-aktivieren.83aec8b5405e.mp4
django shell -c 'from django.conf import settings; assert not settings.DEBUG and "Manifest" in settings.STORAGES["staticfiles"]["BACKEND"], "Asset-Versionierung erforderlich"'
sudo test ! -e "$backup"
sudo install -d -m 700 "$backup"
existing_files=()
created_files=()
for file in "${files[@]}"; do
    if sudo test -f "$app/$file"; then existing_files+=("$file"); else created_files+=("$file"); fi
done
sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${existing_files[@]}"
sudo test -s "$backup/code-before.tar.gz"

rollback() {
    result=$?
    trap - ERR
    set +e
    printf 'Deployment fehlgeschlagen. Stelle Backup %s wieder her.\n' "$backup" >&2
    sudo systemctl stop avf-intern
    sudo tar -xpzf "$backup/code-before.tar.gz" -C "$app"
    for file in "${existing_files[@]}"; do sudo chmod 644 "$app/$file"; done
    for file in "${created_files[@]}"; do sudo rm -f "$app/$file"; done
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
django shell -c 'from django.urls import reverse,resolve; from django.template.loader import get_template; from accounts.views import LoginHelpView; assert resolve(reverse("login_help")).func.view_class is LoginHelpView; get_template("registration/help.html"); get_template("registration/login.html")'
django collectstatic --noinput
sudo systemctl start avf-intern
healthcheck
sudo systemctl is-active --quiet avf-intern
curl --fail --silent --show-error --max-time 15 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' http://127.0.0.1:8010/accounts/hilfe/ > "$stage/help.html"
grep -q '<details class="help-video">' "$stage/help.html"
grep -Eq 'js/help(\.[a-f0-9]+)?\.js' "$stage/help.html"
sudo test -s /srv/avf-intern/static/js/help.js
if grep -q 'Du kannst jederzeit pausieren' "$stage/help.html"; then
    printf 'Alter Videohinweis noch vorhanden.\n' >&2
    false
fi
trap - ERR
printf 'Aufklappbare Videokarte installiert. Backup: %s\n' "$backup"
