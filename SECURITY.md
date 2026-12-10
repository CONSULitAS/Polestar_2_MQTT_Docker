# Security Policy

## Unterstützte Versionen

Sicherheitsupdates erhalten ausschließlich das zuletzt veröffentlichte Image
(`consulitas/polestar_2_mqtt_docker:latest`) sowie der aktuelle `main`-Branch.
Ältere Tags werden nicht separat gepflegt.

## Sicherheitslücke melden

Bitte **keine öffentlichen Issues** für Sicherheitslücken anlegen. Nutze
stattdessen das private Meldeverfahren von GitHub:

1. Repository öffnen: <https://github.com/CONSULitAS/Polestar_2_MQTT_Docker>
2. Reiter **Security** → **Report a vulnerability**
3. Beschreibung mit Auswirkung, betroffener Version/Commit und
   Reproduktionsschritten einreichen

Alternativ ist eine E-Mail an den im Repository-Profil hinterlegten
Maintainer möglich.

Hilfreich sind:

- betroffene Datei bzw. Komponente (z. B. `src/polestar_mqtt/`, `Dockerfile`,
  Workflow unter `.github/workflows/`),
- Angriffsvektor und erwartete Auswirkung,
- minimaler Reproduktionsfall ohne echte Zugangsdaten,
- Vorschlag für eine Behebung, falls vorhanden.

## Meldeumfang

Besonders relevant sind:

- Umgang mit Tokens und Zugangsdaten (Logs, Prozess-ENV, Image),
- OAuth-Token-Beschaffung und API-Zugriff (`src/polestar_mqtt/polestar_api.py`,
  `src/polestar_mqtt/config.py`),
- MQTT- und OpenWB-Kommunikation,
- Container- und Compose-Konfiguration,
- CI-Workflows und Supply Chain (Actions, Base-Image, Abhängigkeiten).

## Umgang mit Meldungen

- Eingang wird zeitnah bestätigt; dies ist ein Freizeitprojekt, daher ohne
  garantierte Frist.
- Bitte keine Details veröffentlichen, bevor ein Fix verfügbar ist.
- Nach der Behebung wird die Meldung – nach Absprache – im Changelog bzw. in
  der Release-Notiz gewürdigt.

## Keine Secrets in Meldungen

Bitte niemals echte Passwörter, Refresh-Tokens, Session-Cookies, VINs oder
vollständige API-Antworten mitsenden. Platzhalter oder gekürzte Ausgaben
genügen.
