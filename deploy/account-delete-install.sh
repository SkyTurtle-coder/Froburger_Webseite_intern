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

# Update only the author fields, preserving server-specific forum model changes.
forum_update=$(mktemp "/tmp/$release/forum-models.XXXXXX")
sudo python3 - "$app/forum/models.py" "$forum_update" <<'PYTHON'
from pathlib import Path
import sys

source, destination = map(Path, sys.argv[1:])
content = source.read_bytes()
lines = content.splitlines(keepends=True)
for relation in ("forum_issues", "forum_comments"):
    before = f'    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="{relation}")'.encode()
    after = before.replace(b"models.PROTECT", b"models.SET_NULL, null=True, blank=True")
    matches = [i for i, line in enumerate(lines) if line.rstrip(b"\r\n") in (before, after)]
    if len(matches) != 1:
        sys.exit(f"Unexpected forum author field: {relation}")
    index = matches[0]
    if lines[index].startswith(before):
        lines[index] = lines[index].replace(before, after, 1)
destination.write_bytes(b"".join(lines))
PYTHON

sudo systemctl is-active --quiet avf-intern
if ! apply_patch --reverse --check 2>/dev/null; then
    apply_patch --check
    sudo install -d -m 700 "$backup"
    sudo install -m 600 "$patch_file" "$backup/account-delete.patch"
    apply_patch
fi

if ! sudo cmp -s "$forum_update" "$app/forum/models.py"; then
    sudo install -d -m 700 "$backup"
    sudo cp -p "$app/forum/models.py" "$backup/forum-models.py"
    sudo install -o avfapp -g avfapp -m 644 "$forum_update" "$app/forum/models.py"
fi

# git apply inherits the restrictive deployment umask for written files.
# Repair permissions on retries as well, including files patched before a failed check.
changed_files=$(git apply --numstat "$patch_file" | cut -f3)
while IFS= read -r file; do
    sudo chown avfapp:avfapp "$app/$file"
    sudo chmod 644 "$app/$file"
done <<< "$changed_files"

django check
django migrate documents --noinput
django migrate forum --noinput
sudo systemctl restart avf-intern
curl --fail --silent --show-error --retry 5 --retry-connrefused --retry-delay 2 \
    --max-time 10 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' \
    http://127.0.0.1:8010/healthz/
