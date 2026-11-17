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
    sudo git -c safe.directory="$app" -C "$app" apply --exclude=static/forum/forum.css "$@" "$patch_file"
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

# The forum change is append-only. Preserve every existing server rule instead
# of requiring the old end-of-file context to match a particular revision.
sudo cat "$app/static/forum/forum.css" > "$stage/forum-before.css"
python3 - "$patch_file" "$stage/forum-before.css" "$stage/forum-after.css" <<'PY'
from pathlib import Path
import sys
patch, before, after = map(Path, sys.argv[1:])
section = patch.read_text().split("diff --git a/static/forum/forum.css b/static/forum/forum.css\n")
if len(section) != 2:
    raise SystemExit("Forum-Patch fehlt oder ist mehrdeutig.")
lines = section[1].split("diff --git ", 1)[0].splitlines()
if any(line.startswith("-") and not line.startswith("--- ") for line in lines):
    raise SystemExit("Forum-Patch ist nicht rein ergaenzend. Abbruch.")
addition = "\n".join(line[1:] for line in lines if line.startswith("+") and not line.startswith("+++ ")) + "\n"
marker = "/* Portal design language */"
if addition.count(marker) != 1 or not addition.startswith("\n" + marker):
    raise SystemExit("Unerwarteter Forum-Designblock. Abbruch.")
original = before.read_bytes()
normalized = original.decode("utf-8").replace("\r\n", "\n")
if marker in normalized:
    if normalized.count(marker) != 1 or not normalized.endswith(addition):
        raise SystemExit("Abweichender Portal-Designblock im Forum. Nichts ueberschrieben.")
    after.write_bytes(original)
else:
    separator = b"" if original.endswith(b"\n") else b"\n"
    after.write_bytes(original + separator + addition.encode("utf-8"))
PY
patch_needed=1
if apply_patch --reverse --check 2>/dev/null; then
    patch_needed=0
elif ! apply_patch --check; then
    printf 'app.css oder navigation.css weicht vom erwarteten Stand ab. Keine Dateien geaendert; Serverstand vergleichen.\n' >&2
    exit 1
fi
if [[ "$patch_needed" = 0 ]] && cmp -s "$stage/forum-before.css" "$stage/forum-after.css"; then
    printf 'Dieses Design ist bereits installiert.\n'
    exit 0
fi

django check
# Hashed asset names make browsers load the new CSS immediately.
django shell -c 'from django.conf import settings; assert "Manifest" in settings.STORAGES["staticfiles"]["BACKEND"], "Zuerst Asset-Versionierung deployen"'
sudo test ! -e "$backup"
sudo install -d -m 700 "$backup"
sudo cmp "$app/static/forum/forum.css" "$stage/forum-before.css"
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
sudo cmp "$app/static/forum/forum.css" "$stage/forum-before.css"
if [[ "$patch_needed" = 1 ]]; then apply_patch; fi
sudo install -m 644 -o avfapp -g avfapp "$stage/forum-after.css" "$app/static/forum/forum.css"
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
