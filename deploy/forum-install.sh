#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release="${1:?Release fehlt}"
hash="${2:?Paket-Pruefsumme fehlt}"
baseline_hash="${3:?Baseline-Pruefsumme fehlt}"
mode="${4:-install}"
[[ "$release" =~ ^avf-forum-[0-9]{8}-[0-9]{6}$ ]]
[[ "$hash" =~ ^[a-f0-9]{64}$ ]]
[[ "$mode" == update || "$mode" == install ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
shared=(config/settings.py config/urls.py core/context_processors.py templates/base.html templates/partials/navigation_links.html)
paths=("${shared[@]}" forum templates/forum static/forum static/vendor/pdfjs)

django() {
    sudo systemd-run --quiet --wait --pipe --collect \
        --property=User=avfapp --property=Group=avfapp \
        --property=WorkingDirectory="$app" \
        --property=EnvironmentFile=/etc/avf-intern/avf-intern.env \
        /srv/avf-intern/venv/bin/python manage.py "$@"
}

check_service() {
    for attempt in 1 2 3 4 5; do
        if curl --fail --silent --max-time 10 http://127.0.0.1:8010/healthz/ > /dev/null; then
            sudo systemctl is-active --quiet avf-intern
            return
        fi
        sleep 2
    done
    return 1
}

rollback_update() {
    result=$?
    trap - ERR
    set +e
    printf 'Forum-Update fehlgeschlagen. Stelle Backup wieder her: %s\n' "$backup" >&2
    sudo tar -xzf "$backup/code-before.tar.gz" -C "$app"
    django collectstatic --noinput
    sudo systemctl restart avf-intern
    check_service || printf 'Dienst pruefen: sudo systemctl status avf-intern\n' >&2
    exit "$result"
}

if [[ "$mode" == update ]]; then
    files=(forum/forms.py forum/views.py static/forum/forum.css static/forum/reader.js
        templates/forum/base.html templates/forum/comment.html templates/forum/detail.html
        templates/forum/list.html templates/forum/pagination.html)
    printf '%s  %s\n' "$hash" "$stage/forum.tar.gz" | sha256sum --check --status
    mkdir "$stage/new"
    tar -xzf "$stage/forum.tar.gz" -C "$stage/new" "${files[@]}"
    for file in "${files[@]}"; do
        test -s "$stage/new/$file"
        sudo test -f "$app/$file"
    done
    django check
    check_service
    sudo install -d -m 700 "$backup"
    sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${files[@]}"
    sudo test -s "$backup/code-before.tar.gz"
    trap rollback_update ERR
    for file in "${files[@]}"; do
        sudo install -m 644 -o avfapp -g avfapp "$stage/new/$file" "$app/$file"
    done
    django check
    django collectstatic --noinput
    sudo systemctl restart avf-intern
    check_service
    trap - ERR
    printf 'Forum aktualisiert. Backup: %s\n' "$backup"
    exit 0
fi

[[ "$baseline_hash" =~ ^[a-f0-9]{64}$ ]]
command -v diff3 > /dev/null || { printf 'diff3 fehlt auf dem Server (Paket diffutils). Nichts installiert.\n' >&2; exit 1; }
printf '%s  %s\n' "$hash" "$stage/forum.tar.gz" "$baseline_hash" "$stage/baseline.tar.gz" | sha256sum --check --status
mkdir "$stage/new" "$stage/baseline" "$stage/current" "$stage/merged"
tar -xzf "$stage/forum.tar.gz" -C "$stage/new"
tar -xzf "$stage/baseline.tar.gz" -C "$stage/baseline"
sudo test -f "$app/manage.py"
sudo test -f /etc/avf-intern/avf-intern.env
sudo test ! -e "$backup"
sudo systemctl is-active --quiet avf-intern
# Merge only the Forum delta into the actual server version. Never print file
# contents: settings may contain server-specific credentials.
conflicts=0
for file in "${shared[@]}"; do
    mkdir -p "$stage/current/$(dirname "$file")" "$stage/merged/$(dirname "$file")"
    # Older Windows-built packages may contain CRLF. Normalize all three
    # merge inputs, not just the current server file.
    sed -i 's/\r$//' "$stage/baseline/$file" "$stage/new/$file"
    sudo cat "$app/$file" | sed 's/\r$//' > "$stage/current/$file"
    if [[ "$file" == config/settings.py ]]; then
        if ! python3 "$stage/enable_forum.py" "$stage/current/$file" "$stage/merged/$file"; then
            conflicts=1
            continue
        fi
    elif ! diff3 --merge --show-overlap -- "$stage/current/$file" "$stage/baseline/$file" "$stage/new/$file" > "$stage/merged/$file"; then
        printf 'Zusammenfuehrung nicht eindeutig: %s. Nichts installiert. Serverstand bleibt erhalten.\n' "$file" >&2
        conflicts=1
        continue
    fi
    printf 'Forum-Ergaenzung vorbereitet: %s (Servereinstellungen erhalten).\n' "$file"
done
test "$conflicts" = 0
python3 - "$stage/merged" <<'PY'
import ast
import pathlib
import sys
for path in pathlib.Path(sys.argv[1]).rglob('*.py'):
    try:
        ast.parse(path.read_text(encoding='utf-8'), filename=path.name)
    except SyntaxError as error:
        raise SystemExit(f'Syntaxpruefung fehlgeschlagen: {path.name}, Zeile {error.lineno}. Nichts installiert.')
PY
django check
django shell -c 'from django.conf import settings; d=settings.DATABASES["default"]; assert d["ENGINE"] == "django.db.backends.mysql" and d["NAME"] == "avf_intern", "Unerwartete Datenbank"'
sudo install -d -m 700 "$backup"
existing=()
for path in "${paths[@]}"; do
    if sudo test -e "$app/$path"; then existing+=("$path"); fi
done
sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${existing[@]}"
sudo test -s "$backup/code-before.tar.gz"
rollback() {
    result=$?
    trap - ERR
    set +e
    printf 'Deployment fehlgeschlagen. Stelle vorherigen Code aus %s wieder her.\n' "$backup" >&2
    sudo systemctl stop avf-intern
    sudo tar -xzf "$backup/code-before.tar.gz" -C "$app"
    django collectstatic --noinput
    sudo systemctl start avf-intern
    sudo systemctl is-active --quiet avf-intern || printf 'Dienst pruefen: sudo systemctl status avf-intern\n' >&2
    printf 'Neue Forum-Tabellen bleiben zur Datensicherung erhalten. Datenbank-Backup: %s/database.sql\n' "$backup" >&2
    exit "$result"
}
trap rollback ERR
sudo systemctl stop avf-intern
sudo sh -c 'umask 077; mariadb-dump --single-transaction avf_intern > "$1"' sh "$backup/database.sql"
sudo test -s "$backup/database.sql"
sudo tar -xzf "$stage/forum.tar.gz" -C "$app" forum templates/forum static/forum static/vendor/pdfjs
# tar can create this implicit parent as root:0700 under our private umask.
sudo install -d -m 755 -o avfapp -g avfapp "$app/static/vendor"
for file in "${shared[@]}"; do sudo cp "$stage/merged/$file" "$app/$file"; done
for path in "${paths[@]}"; do sudo chown -R avfapp:avfapp "$app/$path"; done
django check
django migrate forum --noinput
django collectstatic --noinput
django shell -c 'from forum.models import Issue, Comment, CommentLike; from django.urls import reverse; Issue.objects.exists(); Comment.objects.exists(); CommentLike.objects.exists(); assert reverse("forum:list") == "/forum/"'
sudo systemctl start avf-intern
check_service
trap - ERR
printf 'Forum installiert. Backup: %s\n' "$backup"
