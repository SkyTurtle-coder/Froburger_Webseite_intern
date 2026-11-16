# Login-Hilfe

Quellcode: `e55eb88`. Oeffentliche Hilfeseite `/accounts/hilfe/` und Hilfekachel auf der Anmeldung.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy\Deploy-LoginHelp.ps1 -Deploy
```

Ohne Schalter nur lokaler Paketbau. Gezielter Patch fuer sechs Laufzeitdateien mit Hash-Pruefung, Konfliktpruefung und Codebackup. Der Dienst wird kurz gestoppt. Anschliessend laufen Django-Check, Template-/URL-Pruefung, collectstatic und Healthcheck. Die Hilfeseite wird ohne Login per HTTP abgerufen. Keine Datenbankmigration. Bei Fehlern werden gesicherte Dateien wiederhergestellt und neu hinzugefuegte Templates entfernt.

Validiert: 18 UI-Tests, Chromium-Ansichten von Login/Hilfe bei 320, 390, 499 und 1280 px ohne horizontalen Ueberlauf, Bash-Syntax und lokaler Paketbau. Der Patch wurde isoliert angewendet, nach Normalisierung der Zeilenenden mit dem Zielcommit verglichen und auf Rueckwaerts-Anwendbarkeit geprueft. Kein Produktionsdeployment durchgefuehrt.

Die Seite nennt weiterhin nur den Administrator, da keine Kontaktadresse vorgegeben wurde.
