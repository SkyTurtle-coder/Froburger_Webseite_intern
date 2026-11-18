#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release="${1:?Release fehlt}"
expected_hash="${2:?Pruefsumme fehlt}"
[[ "$release" =~ ^avf-help-video-[0-9]{8}-[0-9]{6}$ ]]
[[ "$expected_hash" =~ ^[a-f0-9]{64}$ ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
patch_file=$stage/help-video.patch
files=(templates/registration/help.html static/css/app.css static/js/help.js static/images/help/activation-poster.svg)
printf '%s  %s\n' "$expected_hash" "$patch_file" | sha256sum --check --status
video_name=konto-aktivieren.83aec8b5405e.mp4
video_hash=83aec8b5405e3db70e77364743249be3f83592640ab4ec01f2ca670b27b41720
video_dir=/srv/avf-intern/media/public/help-videos
video_path=$video_dir/$video_name
printf '%s  %s\n' "$video_hash" "$stage/$video_name" | sha256sum --check --status
video_existed=0
if sudo test -e "$video_path"; then
    printf '%s  %s\n' "$video_hash" "$video_path" | sudo sha256sum --check --status
    video_existed=1
fi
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
prepare_poster_directory() {
    # git apply runs as root under umask 077. Its newly created directories
    # would otherwise be mode 0700 and unreadable by collectstatic (avfapp).
    # Also repairs the empty directory left by the previous failed rollback.
    sudo test ! -L "$app/static/images/help"
    sudo install -d -m 755 -o avfapp -g avfapp "$app/static/images/help"
    sudo -u avfapp test -r "$app/static/images/help"
    sudo -u avfapp test -x "$app/static/images/help"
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

if [[ "$video_existed" = 1 ]] && apply_patch --reverse --check 2>/dev/null; then
    printf 'Diese Aenderung ist bereits installiert.\n'
    exit 0
fi
# Refuse conflicting server changes; do not overwrite entire shared files.
apply_patch --check
django check
django shell -c 'from django.conf import settings; from pathlib import Path; assert not settings.DEBUG and "Manifest" in settings.STORAGES["staticfiles"]["BACKEND"], "Asset-Versionierung erforderlich"; assert Path(settings.MEDIA_ROOT).resolve() == Path("/srv/avf-intern/media"), "Unerwartetes MEDIA_ROOT"' 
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
    if [[ "$video_existed" = 0 ]]; then sudo rm -f "$video_path"; fi
    prepare_poster_directory
    if ! django collectstatic --noinput; then
        printf 'ACHTUNG: collectstatic beim Rollback fehlgeschlagen. Backup: %s\n' "$backup" >&2
    fi
    sudo systemctl start avf-intern
    if ! healthcheck; then
        printf 'Wiederherstellung bitte pruefen: sudo systemctl status avf-intern\n' >&2
    fi
    exit "$result"
}
trap rollback ERR
prepare_poster_directory
sudo install -d -m 755 -o avfapp -g avfapp "$video_dir"
if [[ "$video_existed" = 0 ]]; then
    sudo install -m 644 -o avfapp -g avfapp "$stage/$video_name" "$video_path"
fi
sudo systemctl stop avf-intern
apply_patch
for file in "${files[@]}"; do
    sudo chown avfapp:avfapp "$app/$file"
    sudo chmod 644 "$app/$file"
done
django check

django collectstatic --noinput
sudo systemctl start avf-intern
healthcheck
sudo systemctl is-active --quiet avf-intern
curl --fail --silent --show-error --max-time 15 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' http://127.0.0.1:8010/accounts/hilfe/ > "$stage/help.html"
grep -q 'help-hero' "$stage/help.html"
grep -Eq 'js/help(\.[a-f0-9]+)?\.js' "$stage/help.html"
sudo test -s /srv/avf-intern/static/js/help.js
grep -q "$video_name" "$stage/help.html"
grep -q 'help-video__play' "$stage/help.html"
django shell -c 'from django.contrib.staticfiles.storage import staticfiles_storage as s; assert s.exists(s.stored_name("images/help/activation-poster.svg"))' 
curl --fail --silent --show-error --max-time 30 --max-filesize 2048 --range 0-1023 -D "$stage/video-headers.txt" "https://intern.avfroburger.ch/media/public/help-videos/$video_name" -o "$stage/video-sample.bin"
grep -Eq '^HTTP/[^ ]+ 206' "$stage/video-headers.txt"
[[ $(wc -c < "$stage/video-sample.bin") = 1024 ]]
trap - ERR
printf 'Hilfe-Video installiert. Backup: %s\n' "$backup"
