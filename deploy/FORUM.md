# Forum

Alle angemeldeten Mitglieder lesen PDF-Ausgaben, kommentieren, antworten und
liken Kommentare. ADMIN und WEB_X verwalten Ausgaben und moderieren Kommentare.
Ausgaben und neue Kommentarstränge erscheinen neueste zuerst. «Beliebt» sortiert
Kommentarstränge nach Likes und bei Gleichstand nach Aktualität. Antworten
erscheinen chronologisch. Direktlinks öffnen die betreffende Antwort auch in
einem eingeklappten Strang. Gelöschte Kommentare werden geleert, ihre
Antworten bleiben erhalten. Änderungen tragen einen Zeitstempel.

Antworten benachrichtigen den direkten Kommentarverfasser über die bestehende
Django-Mailkonfiguration. Keine Mail bei eigenen Antworten, Likes, Bearbeitungen,
gelöschten Elternkommentaren oder inaktiven Empfängern. SMTP-Fehler werden geloggt;
der Kommentar bleibt gespeichert. Es gibt keine automatische Mail-Wiederholung.

PDFs: maximal 20 MB, nur über authentifizierte Forum-Endpunkte; Speicherung unter
MEDIA_ROOT/protected/forum. Nginx muss wie bisher /media/ sperren (ausser
/media/public/). PDF.js 6.3.289 samt Fonts, CMaps und WASM liegt lokal unter
static/vendor/pdfjs; keine externen PDF-Dienste oder CDN-Aufrufe im Browser.
Die ES-Module verwenden .js-Dateiendungen für bestehende Nginx-MIME-Zuordnungen.

## Lokal prüfen

```powershell
.venv/Scripts/python.exe manage.py test forum.tests --noinput
# Optional: benötigt Playwright und dessen Chromium-Browser.
.venv/Scripts/python.exe manage.py test forum.tests_browser --noinput
```

## Installation

Für die Überarbeitung eines bereits installierten Forums wird gezielt der
Reader, die Diskussion und die Ausgabenliste aktualisiert. Der aktuelle
Git-Commit ist die Paketquelle. Mit `-Commit <SHA>` lässt sich ein bestimmter
Commit auswählen. Der Installer sichert die betroffenen Dateien, sammelt
statische Dateien und startet den Dienst neu. Dafür ist keine Migration nötig.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy\Deploy-Forum.ps1 -UpdateOnly -Deploy
```

Für eine Erstinstallation gilt der folgende Ablauf.

In lokaler PowerShell, nicht auf dem Server:

```powershell
Set-Location 'C:\Users\phili\Local Sites\av-froburger\app'
powershell -NoProfile -ExecutionPolicy Bypass -File .\intern\deploy\Deploy-Forum.ps1 -Deploy
```

Ohne `-Deploy` wird nur das Paket vorbereitet. Das Skript nimmt ausschliesslich
committete Forum-Dateien aus dem lokalen Branch `feature/forum` und nennt den
vollständigen Commit. Lokale Dokument-/Tabellenänderungen bleiben ausserhalb des
Pakets. In settings.py wird ausschliesslich der Forum-Eintrag zur vorhandenen
INSTALLED_APPS-Liste ergänzt; die Datei wird dabei nicht ausgeführt. Die übrigen
Forum-Ergänzungen werden mit `diff3` in die vorhandenen gemeinsamen
Serverdateien übernommen. Einstellungen und unabhängige Serveränderungen bleiben
erhalten. Bei einem Zusammenführungskonflikt stoppt das Skript vor der Installation;
Dateiinhalte oder Geheimnisse werden dabei nicht ausgegeben.
Archive werden ausdrücklich mit `core.autocrlf=false` erstellt. Vor dem
Vergleich normalisiert der Installer alle drei Textversionen auf LF, damit
Windows-Zeilenenden keine scheinbaren Zusammenführungskonflikte erzeugen.

Ziel: debian@179.237.81.250, /srv/avf-intern/app. Das Skript sichert Code und
MariaDB-Datenbank avf_intern, installiert die Forum-Migration, sammelt statische
Dateien und startet avf-intern neu. Keine neuen Python-Abhängigkeiten.
Bei Fehlern wird der gesicherte Code zurückkopiert. Neue Datenbanktabellen
bleiben erhalten; es erfolgt kein automatischer Datenbank-Restore oder Löschen
von Forum-Daten. Vor einem erneuten Versuch Migration und Fehlermeldung prüfen.

Nach der Installation eine echte Ausgabe als Web-X/Admin hochladen und eine
Antwort mit einem zweiten Konto testen. Der produktive SMTP-Versand wird durch
die lokalen Tests nicht verifiziert.
