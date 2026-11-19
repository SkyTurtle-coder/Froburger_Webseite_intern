#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release=${1:?}
patch_hash=${2:?}
media_hash=${3:?}
[[ "$release" =~ ^avf-help-streaming-[0-9]{8}-[0-9]{6}$ ]]
[[ "$patch_hash" =~ ^[a-f0-9]{64}$ && "$media_hash" =~ ^[a-f0-9]{64}$ ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
media_name=activation-5a707b24e20d-hls-v1
media=/srv/avf-intern/media/public/help-videos/$media_name
files=(templates/registration/help.html static/js/help.js static/vendor/hls/hls-1.7.4.light.min.js static/vendor/hls/LICENSE)
printf '%s  %s\n' "$patch_hash" "$stage/player.patch" "$media_hash" "$stage/media.tar" | sha256sum --check --status
django() {
    sudo systemd-run --quiet --wait --pipe --collect --property=User=avfapp --property=Group=avfapp \
      --property=WorkingDirectory="$app" --property=EnvironmentFile=/etc/avf-intern/avf-intern.env \
      /srv/avf-intern/venv/bin/python manage.py "$@"
}
patch_code() { sudo git -c safe.directory="$app" -C "$app" apply "$@" "$stage/player.patch"; }
health() {
    for attempt in 1 2 3 4 5; do
        if curl -fsS --max-time 10 -H 'Host: intern.avfroburger.ch' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8010/healthz/ | grep -q '"status": "ok"'; then return 0; fi
        sleep 2
    done
    return 1
}
sudo systemctl is-active --quiet avf-intern
if patch_code --reverse --check 2>/dev/null && sudo test -s "$media/master.m3u8"; then
    printf 'Streaming bereits installiert.\n'; exit 0
fi
patch_code --check
django check
django shell -c 'from django.conf import settings; assert not settings.DEBUG and "Manifest" in settings.STORAGES["staticfiles"]["BACKEND"]; assert str(settings.MEDIA_ROOT) == "/srv/avf-intern/media"'
mkdir "$stage/media"
tar -xf "$stage/media.tar" -C "$stage/media"
python3 - "$stage/media" <<'PY'
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve()
for relative, expected in json.loads((root/'checksums.json').read_text()).items():
    path=(root/relative).resolve()
    assert path.is_relative_to(root) and path.is_file(), relative
    with path.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==expected, relative
PY
sudo test ! -e "$backup"
sudo install -d -m 700 "$backup"
existing=(); created=()
for file in "${files[@]}"; do
    if sudo test -f "$app/$file"; then existing+=("$file"); else created+=("$file"); fi
done
sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${existing[@]}"
rollback() {
    result=$?; trap - ERR; set +e
    sudo systemctl stop avf-intern
    sudo tar -xpzf "$backup/code-before.tar.gz" -C "$app"
    for file in "${created[@]}"; do sudo rm -f "$app/$file"; done
    # Any new directory remains readable during rollback collectstatic.
    django collectstatic --noinput
    sudo systemctl start avf-intern
    health || printf 'Dienst pruefen: sudo systemctl status avf-intern\n' >&2
    printf 'Streaming-Update fehlgeschlagen. Code-Backup: %s. Neue Mediendateien bleiben fuer einen erneuten Versuch erhalten.\n' "$backup" >&2
    exit "$result"
}
trap rollback ERR
if sudo test -e "$media"; then
    sudo diff -r --exclude=encode.log "$stage/media" "$media"
else
    sudo install -d -m 755 -o avfapp -g avfapp "$media"
    sudo cp -R "$stage/media/." "$media/"
    sudo find "$media" -type d -exec chmod 755 {} +
    sudo find "$media" -type f -exec chmod 644 {} +
    sudo chown -R avfapp:avfapp "$media"
fi
# Validate the actual public web-server MIME types before changing the player.
url=https://intern.avfroburger.ch/media/public/help-videos/$media_name
curl -fsS --max-time 20 -D "$stage/master.headers" "$url/master.m3u8" -o "$stage/master.remote"
cmp "$stage/master.remote" "$stage/media/master.m3u8"
grep -Eiq '^content-type: *(application/vnd.apple.mpegurl|application/x-mpegurl)' "$stage/master.headers"
curl -fsS --max-time 20 -I "$url/480/segment-000.ts" > "$stage/segment.headers"
grep -Eiq '^content-type: *video/mp2t' "$stage/segment.headers"
sudo install -d -m 755 -o avfapp -g avfapp "$app/static/vendor" "$app/static/vendor/hls"
sudo systemctl stop avf-intern
patch_code
for file in "${files[@]}"; do sudo chown avfapp:avfapp "$app/$file"; sudo chmod 644 "$app/$file"; done
django check
django collectstatic --noinput
sudo systemctl start avf-intern
health
curl -fsS --max-time 20 -H 'Host: intern.avfroburger.ch' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8010/accounts/hilfe/ > "$stage/help.html"
grep -q "$media_name/master.m3u8" "$stage/help.html"
grep -Eq 'hls-1.7.4.light.min\.[a-f0-9]{12}\.js' "$stage/help.html"
trap - ERR
printf 'Adaptives Streaming installiert. Backup: %s\n' "$backup"
