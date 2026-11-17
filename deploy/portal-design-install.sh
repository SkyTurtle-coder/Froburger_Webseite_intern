#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release="${1:?Release fehlt}"
expected_hash="${2:?Pruefsumme fehlt}"
[[ "$release" =~ ^avf-portal-design-[0-9]{8}-[0-9]{6}$ ]]
[[ "$expected_hash" =~ ^[a-f0-9]{64}$ ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
patch_file=$stage/portal-design.patch
files=(static/css/app.css static/css/navigation.css static/forum/forum.css)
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
if ! apply_patch --check; then
    printf 'Patch passt nicht zum Serverstand. Zuerst Hilfe-Redesign, Admin-Profilbilder und Asset-Versionierung deployen.\n' >&2
    exit 1
fi
django check
# Hashed asset names make browsers load the new CSS immediately.
django shell -c 'from django.conf import settings; assert "Manifest" in settings.STORAGES["staticfiles"]["BACKEND"], "Zuerst Asset-Versionierung deployen"'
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
    sudo tar -xpzf "$backup/code-before.tar.gz" -C "$app"
    for file in "${files[@]}"; do sudo chmod 644 "$app/$file"; done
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
django collectstatic --noinput
django shell -c 'from django.contrib.staticfiles.storage import staticfiles_storage as s; from pathlib import Path; names=["css/app.css", "css/navigation.css", "forum/forum.css"]; assert all("Portal design language" in Path(s.path(s.stored_name(n))).read_text(encoding="utf-8") for n in names)'
sudo systemctl start avf-intern
healthcheck
sudo systemctl is-active --quiet avf-intern
curl --fail --silent --show-error --max-time 15 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' http://127.0.0.1:8010/accounts/login/ > "$stage/login.html"
grep -q 'login-card' "$stage/login.html"
css_path=$(grep -Eo '/static/css/app\.[a-f0-9]{12}\.css' "$stage/login.html" | head -n 1)
[[ -n "$css_path" ]]
curl --fail --silent --show-error --max-time 15 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' "http://127.0.0.1:8010$css_path" > "$stage/app.css"
grep -q 'Portal design language' "$stage/app.css"
curl --fail --silent --show-error --max-time 15 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' http://127.0.0.1:8010/accounts/hilfe/ > "$stage/help.html"
grep -q 'help-hero' "$stage/help.html"
trap - ERR
printf 'Portal-Design installiert. Backup: %s\n' "$backup"
