# PIN-geschützte Anmeldungen

Neue öffentliche Anmeldungen verlangen einen PIN aus 4–6 ASCII-Ziffern. Der PIN
bleibt ein String (führende Nullen), wird mit Django-Passwort-Hashing gespeichert
und weder in öffentlichen Antworten noch im Änderungsprotokoll ausgegeben.

Der bestehende signierte POST-Endpunkt `/api/v1/public/events/<slug>/signup/`
akzeptiert zusätzlich `operation`: `create` (Standard), `read` oder `update`.
Alle Operationen prüfen Öffentlichkeit, Aktivierung und Anmeldeschluss.
`read` benötigt `vulgo` und `pin`; `update` zusätzlich `attending` und `values`.
Die Bearbeitung identifiziert den Eintrag anhand von Anlass, normalisiertem Vulgo
und PIN. Das Vulgo bleibt öffentlich unveränderlich; der Admin kann es ändern.
PINs und persönliche Antworten werden nur per POST transportiert; Antworten
tragen `Cache-Control: no-store`. Die Signatur enthält die gesamte Nutzlast,
einschliesslich Operation und PIN. Bestehende Replay-Prüfung bleibt aktiv.

Nach jeweils fünf falschen gültig formatierten PIN-Eingaben wird der Eintrag
gesperrt, gestaffelt: 15 Minuten, 1, 4, 12 und danach jeweils 24 Stunden
(Migration 0014, Feld `pin_penalty_level`). Die Sperre gilt unabhängig von der
IP-Adresse, damit auch verteilte Angriffe höchstens fünf Versuche pro Tag
erhalten. Zähler, Stufe und Sperre liegen in der Datenbank und überleben
Cache-Neustarts. Nur eine erfolgreiche Prüfung oder ein Admin-Reset des PINs
setzt sie zurück.

Im internen Anlasseditor setzt das optionale Feld „Neuen PIN setzen“ einen ersten
oder neuen PIN. Leer bedeutet unverändert. Bearbeiten und Löschen verlangen dort
weiterhin nur die bestehenden Rollen ADMIN/WEB_X, keinen PIN und keine offene
Anmeldefrist. PIN-Resets werden ohne PIN/Hash im Audit als `pin_reset` protokolliert.
Es gibt keine automatische Wiederherstellung und keine E-Mail-Zustellung.

## Einführung

Backend und WordPress-Plugin `avf-events-integration` müssen gemeinsam eingeführt
werden: Der alte Client sendet keinen PIN, das alte Backend kennt ihn nicht.
In einem kurzen Wartungsfenster Datenbank sichern, Backend-Dateien ausliefern,
`python manage.py migrate events` ausführen, Django neu starten und das passende
WordPress-Plugin ausliefern. Anschliessend öffentliche Seiten-/Plugin-Caches
leeren, damit die neuen Formulare und Skripte erscheinen.

Migration 0009 ergänzt ausschliesslich Felder mit leeren/default Werten. Bestehende
Anmeldungen werden nicht umgeschrieben und erhalten keinen Standard-PIN. Diese
bleiben zunächst über den Admin bearbeitbar. Der Admin darf einen PIN erst nach
Zuordnung zur anfragenden Person setzen und dieser direkt mitteilen.

Bei einem Rollback beide Code-Stände gemeinsam zurücksetzen. Die zusätzlichen
Datenbankfelder können zunächst bestehen bleiben; eine Rückwärtsmigration würde
die bereits vergebenen PIN-Hashes und Sperrzustände verlieren.

## Prüfung

`python manage.py test events --noinput` prüft unter anderem PIN-Längen, Hashing,
führende Nullen, Sperre, Legacy-Einträge, private Daten, Feldvalidierung,
Anmeldeschluss, Admin-Reset und Berechtigungen. Zusätzlich:
`python manage.py check` und `python manage.py makemigrations events --check --dry-run`.

WordPress-PHP-/Browserprüfungen stehen im Plugin unter `tests/signup-pin-check.php`
und `tests/signup-pin-browser.py`. Die Browserprüfung nutzt echte Formular- und
Asset-Dateien mit simulierten API-Antworten. Vor dem Live-Einsatz ist ein gemeinsamer
WordPress-/Django-Test auf einer nachweislich isolierten Umgebung inklusive neuer
Anmeldung, Bearbeitung und internem Reset erforderlich. `test.avfroburger.ch` teilt
laut Deployment-Runbook die Produktionsdatenbank und darf dafür nicht verwendet
werden. Die lokale WordPress-Domain war bei der Umsetzung
nicht erreichbar; es wurden keine Live-Anmeldungen geändert.

## Teilprogrammfristen (Migration 0016)

Im Anlasseditor erhält jede Zusatzspalte einen optionalen «Anmeldeschluss dieses
Teilprogramms» in Schweizer Zeit. Ohne Eingabe gilt die Gesamtfrist; eine spätere
Teilfrist verlängert die Gesamtfrist nicht. Bestehende Datensätze bleiben unverändert.

Die Detail-API liefert je Spalte `signup_deadline` (effektive ISO-8601-Frist) und
`signup_closed`. Bei öffentlichen Neuanmeldungen dürfen geschlossene Felder nur
leer/Nein bleiben, auch wenn sie früher Pflichtfelder waren. Beim Bearbeiten werden
nicht mitgesendete geschlossene Werte erhalten. Änderungen werden nach erfolgreicher
PIN-Prüfung mit HTTP 409 / `field_closed` abgelehnt, ohne Fehlversuchszähler zu erhöhen.
Auch die allgemeine Anwesenheit darf eine bereits geschlossene Zusage nicht umgehen.
Berechtigte Organisatoren können im internen Bereich weiterhin korrigieren.

Zusätzliche Tests: `python manage.py test events.tests_signup_deadlines --noinput`.
Für den Live-Einsatz müssen Backend samt Migration 0016 und das zugehörige
WordPress-Update gemeinsam ausgerollt werden, zuerst Django. Die bisherigen
gezielten Tenue-/Mitglieder-Deployskripte enthalten dieses Update nicht.

Gezieltes Deployment aus `app/intern`:
`powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy\Deploy-ProgramDeadlines.ps1 -Deploy`.
Danach das WordPress-Paket `docs/program-deadlines/Deploy-ProgramDeadlines.ps1`
ausführen. Ohne `-Deploy` wird nur lokal gebaut. Voraussetzung: Migration 0015.
Der Installer prüft den Patch vor dem Schreiben und sichert Code sowie Datenbank.
Bei Fehlern vor der Migration wird der Code zurückgesetzt. Sobald die Migration
begonnen hat, bleibt der Dienst bei einem Fehler zur Prüfung gestoppt; die
Datenbank wird niemals automatisch durch ein altes Backup ersetzt.
