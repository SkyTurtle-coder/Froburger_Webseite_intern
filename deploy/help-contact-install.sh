#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
release="${1:?Release fehlt}"
expected_hash="${2:?Pruefsumme fehlt}"
[[ "$release" =~ ^avf-help-contact-[0-9]{8}-[0-9]{6}$ ]]
[[ "$expected_hash" =~ ^[a-f0-9]{64}$ ]]
app=/srv/avf-intern/app
stage=/tmp/$release
backup=/srv/avf-intern/backups/$release
patch_file=$stage/help-contact.patch
files=(accounts/models.py accounts/views.py accounts/help_contact.py accounts/migrations/0017_help_contact_limit.py templates/registration/help.html static/css/app.css)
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
    django migrate accounts 0017_help_contact_limit --check --noinput
    healthcheck
    exit 0
fi
# Refuse conflicting server changes; do not overwrite entire shared files.
apply_patch --check
django check
django shell -c 'from django.conf import settings; from django.db.migrations.recorder import MigrationRecorder; d=settings.DATABASES["default"]; assert d["ENGINE"] == "django.db.backends.mysql" and d["NAME"] == "avf_intern"; assert MigrationRecorder.Migration.objects.filter(app="accounts", name="0016_move_obituaries_to_folder").exists(), "Migration 0016 fehlt"; assert settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend" and settings.EMAIL_HOST, "SMTP-Versand muss konfiguriert sein"'
sudo test ! -e "$backup"
sudo install -d -m 700 "$backup"
existing_files=()
created_files=()
for file in "${files[@]}"; do
    if sudo test -f "$app/$file"; then existing_files+=("$file"); else created_files+=("$file"); fi
done
sudo tar -czf "$backup/code-before.tar.gz" -C "$app" "${existing_files[@]}"
sudo test -s "$backup/code-before.tar.gz"

phase=before_migration
rollback() {
    result=$?
    trap - ERR
    set +e
    if [[ "$phase" != before_migration ]]; then
        sudo systemctl stop avf-intern
        printf 'Migration begonnen oder abgeschlossen. Neuer Code und DB bleiben erhalten; Dienst bleibt gestoppt. Backup: %s. Fehler vor Neustart pruefen.\n' "$backup" >&2
        exit "$result"
    fi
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
sudo sh -c 'umask 077; mariadb-dump --single-transaction avf_intern > "$1"' sh "$backup/database.sql"
sudo test -s "$backup/database.sql"
apply_patch
for file in "${files[@]}"; do
    sudo chown avfapp:avfapp "$app/$file"
    sudo chmod 644 "$app/$file"
done
django check
django shell -c 'from django.db import connection; from django.db.migrations.executor import MigrationExecutor; target=("accounts","0017_help_contact_limit"); plan=MigrationExecutor(connection).migration_plan([target]); assert all((m.app_label,m.name)==target and not backwards for m,backwards in plan), "Unerwarteter Migrationsplan"'
phase=migrating
django migrate accounts 0017_help_contact_limit --noinput
phase=migrated
django shell -c 'from accounts.models import HelpContactLimit; from accounts.help_contact import HelpContactForm; from django.template.loader import get_template; HelpContactLimit.objects.count(); assert HelpContactForm().recipients, "Kein aktiver Admin mit gueltiger E-Mail"; get_template("registration/help.html")'

django collectstatic --noinput
sudo systemctl start avf-intern
healthcheck
sudo systemctl is-active --quiet avf-intern
curl --fail --silent --show-error --max-time 15 --header 'Host: intern.avfroburger.ch' --header 'X-Forwarded-Proto: https' http://127.0.0.1:8010/accounts/hilfe/ > "$stage/help.html"
grep -q 'id_administrator' "$stage/help.html"
trap - ERR
printf 'Hilfe-Kontaktformular installiert. Backup: %s\n' "$backup"
