# TASKS.md

## Stabilisierungsmaßnahmen (Priorität)

- [ ] API-/GraphQL-Fehlerpfad in Notlauf überführen
  - Kontext: Feldänderungen in GraphQL können aktuell komplette Abfragen brechen.
  - Ziel: bei API-Feldfehlern nicht abbrechen, `api_error` setzen, Teilbetrieb weiterlaufen lassen.
  - Akzeptanz: Container bleibt aktiv; Diagnose-Topics enthalten Fehlerursache.

- [ ] MQTT-Reconnect stabilisieren
  - Kontext: TODO im Code (`reconnect to MQTT is not stable`).
  - Ziel: robustes Reconnect-Verhalten bei Broker-Ausfall/Restart.
  - Akzeptanz: automatischer Reconnect ohne manuellen Neustart über längere Laufzeit.

- [ ] Telemetrie-/Response-Validierung weiter härten
  - Kontext: Teilvalidierung vorhanden, aber noch nicht durchgängig für degradierte Teilantworten.
  - Ziel: konsistente defensive JSON-/Feldprüfung für alle API-Pfade.
  - Akzeptanz: keine ungefangenen Exceptions bei unvollständigen Antworten.

## Weitere Aufgaben

- [ ] Token-Logging entschärfen
  - Kontext: `get_api_token()` und `refresh_access_token()` in `src/auth.py` geben den
    vollständigen Refresh-Token (und Teile des Access-Tokens) im Klartext aus.
  - Ziel: nur gekürzte/maskierte Token-Ausgabe, gemäß AGENTS.md ("keine Tokens in Logs").
  - Akzeptanz: Logs enthalten keine vollständigen Tokens mehr; Login/Refresh bleiben unverändert.
- [ ] Login-Code vom alten PingFederate-Verfahren bereinigen
  - Kontext: Der Keycloak-Login ist der neue Standard; `_extract_path_token()`,
    `get_path_token()`, `perform_login()` und der PingFederate-Zweig in
    `get_authorization_code()` existieren nur noch als Fallback.
  - Ziel: Altcode entfernen, sobald Keycloak stabil läuft (ein Login-Weg statt zwei).
  - Akzeptanz: Login läuft ausschließlich über den Keycloak-Flow, keine ungenutzten
    PingFederate-Helfer mehr; Tests und Doku (`doc/architecture.md`) sind angepasst.
- [ ] OpenWB-Topic vollständig per ENV konfigurierbar machen
- [ ] Logging strukturieren
- [ ] Weitere testbare Kernlogik aus `src/Polestar_2_MQTT.py` extrahieren
- [ ] Dauerhaftes Polling, Fehlererholung und sauberes Herunterfahren (M7).
- [ ] MQTT-Reconnect, Container-Status und LWT in der neuen Laufzeit umsetzen.
- [ ] Docker-HEALTHCHECK implementieren und im Dockerfile einbinden.
- [ ] Separate OpenWB-Weiterleitung einschließlich konfigurierbarem Ziel-Topic umsetzen.
- [ ] Telemetrie-/Response-Validierung und strukturierte Diagnose weiter härten.
- [ ] Container-/Release-Abnahme gemäß M8/M8A/M9 abschließen.

## Chronologischer Verlauf

- [x] 2026-12-10: Login-Flow um den neuen Keycloak-Login (`auth.polestar.com`) erweitert; Redirect-Kette, Cookie-Session und T&C-Seite werden abgearbeitet, der PingFederate-Flow bleibt Fallback. Login inklusive Token-Tausch real gegen die Polestar API verifiziert.
- [x] 2026-12-10: `run_local.sh` ohne Argumente reparieren (leeres `APP_ARGS`-Array scheiterte unter `set -u` mit bash 3.2 auf macOS).
- [x] 2026-04-20: Einstiegspunkt abgesichert und GraphQL-Payloads aus dem Hauptskript ausgelagert.
- [x] 2026-04-21: Projektbasis für Agenten und Doku eingeführt.
- [x] 2026-04-21: Lokale GraphQL-Overrides für Container-Betrieb eingeführt.
- [x] 2026-04-24 bis 2026-05-25: GraphQL/API-Felder an API-Änderungen angepasst.
- [x] 2026-04-30: Authentifizierung aus dem Monolith ausgelagert.
- [x] 2026-04-30 bis 2026-05-25: Auth- und Token-Fehlerbehandlung gehärtet.
- [x] 2026-04-30 bis 2026-05-25: MQTT-Status und Diagnose erweitert.
- [x] 2026-05-11: Test-Infrastruktur eingeführt.
- [x] 2026-05-11 bis 2026-05-25: Lokale Laufzeit-/Konfigurationsführung überarbeitet.
