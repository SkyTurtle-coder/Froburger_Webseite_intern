#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

release="${1:?Release fehlt}"
hash="${2:?Pruefsumme fehlt}"
[[ "$release" =~ ^avf-dashboard-birthdays-[0-9]{8}-[0-9]{6}$ ]]
[[ "$hash" =~ ^[a-f0-9]{64}$ ]]
stage=/tmp/$release
app=/srv/avf-intern/app
backup=/srv/avf-intern/backups/$release
patch_file=$stage/birthdays.patch
files=(accounts/views.py core/views.py templates/accounts/profile_detail.html
    templates/core/dashboard.html templates/core/dashboard_birthdays.html
    static/css/dashboard-birthdays.css static/js/dashboard-birthdays.js)
printf '%s  %s\n' "$hash" "$patch_file" | sha256sum --check --status

django() {
    sudo systemd-run --quiet --wait --pipe --collect \
        --property=User=avfapp --property=Group=avfapp \
        --property=WorkingDirectory="$app" \
        --property=EnvironmentFile=/etc/avf-intern/avf-intern.env \
        /srv/avf-intern/venv/bin/python manage.py "$@"
}

healthcheck() {
    local result
    for attempt in 1 2 3 4 5; do
        result=$(curl --fail --silent --show-error --max-time 10 \
            --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' \
            http://127.0.0.1:8010/healthz/) || result=''
        if [[ "$result" == '{"status": "ok"}' ]]; then return 0; fi
        sleep 2
    done
    return 1
}

sudo systemctl is-active --quiet avf-intern
prepared=$stage/prepared
mkdir "$prepared"
existing=()
created=()
for file in "${files[@]}"; do
    if sudo test -f "$app/$file"; then
        mkdir -p "$prepared/$(dirname "$file")"
        sudo cat "$app/$file" | sed 's/\r$//' > "$prepared/$file"
        existing+=("$file")
    else
        created+=("$file")
    fi
done

if git -C "$prepared" apply --reverse --check "$patch_file" 2>/dev/null; then
    printf 'Geburtstags-Update ist bereits installiert.\n'
    exit 0
fi
git -C "$prepared" apply --check "$patch_file"
git -C "$prepared" apply "$patch_file"
for file in "${files[@]}"; do test -s "$prepared/$file"; done

django check
sudo test ! -e "$backup"
sudo install -d -m 700 "$backup"
sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${existing[@]}"
sudo test -s "$backup/code-before.tar.gz"

rollback() {
    local result=$?
    trap - ERR
    set +e
    printf 'Deployment fehlgeschlagen. Stelle Backup %s wieder her.\n' "$backup" >&2
    sudo tar -xpzf "$backup/code-before.tar.gz" -C "$app"
    for file in "${created[@]}"; do sudo rm -f "$app/$file"; done
    django collectstatic --noinput
    sudo systemctl restart avf-intern
    healthcheck || printf 'Dienst pruefen: sudo systemctl status avf-intern\n' >&2
    exit "$result"
}

trap rollback ERR
for file in "${files[@]}"; do
    sudo install -m 644 -o avfapp -g avfapp "$prepared/$file" "$app/$file"
done
django check
django collectstatic --noinput
sudo systemctl restart avf-intern
healthcheck
trap - ERR
printf 'Geburtstags-Update installiert. Backup: %s\n' "$backup"
