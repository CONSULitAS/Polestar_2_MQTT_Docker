# TASKS.md

## Migration auf die offizielle Data Portal API

Die detaillierte, sequenziell abgearbeitete Migration einschließlich des
containerisierten Auth-only-QS-Gates wird in
[`documentation/Migration-Tasks-Data-Portal-API.md`](documentation/Migration-Tasks-Data-Portal-API.md)
geführt. Der alte Polestar-ID-/GraphQL-Code wurde auf Nutzerauftrag entfernt.
Die regulären Startwege verwenden vorerst den Data-Portal-Einmallauf.

## Offene Laufzeitaufgaben

- [ ] Dauerbetrieb über mehrere echte Zyklen und Broker-Neustart beobachten; Neustart nach Absturz und `unhealthy`-Übergang im Container prüfen (M7).
- [ ] Separate OpenWB-Weiterleitung einschließlich konfigurierbarem Ziel-Topic umsetzen.
- [ ] Telemetrie-/Response-Validierung und strukturierte Diagnose weiter härten.
- [ ] Tageszähler über Neustarts persistieren; klären, ob `/token` auf das Tageslimit zählt (M7).
- [ ] Zyklusübergreifende Endpunktausschlüsse, Antwortvertrag (`meta`, Veralten) und Scope-Verhalten gemäß M7-Ergänzungen umsetzen.
- [ ] `is-at-charge-location` für Polestar 2 ausschließen und `charge-locations` per `debug_responses` prüfen.
- [ ] Container-/Release-Abnahme gemäß M8/M8A/M9 abschließen.

## Nächster vorbereiteter Umsetzungsschritt

2026-10-10: Vor dem Dauerbetrieb die HTTP-Retry-Grenzen absichern: höchstens ein
erzwungener Token-Neubezug pro Request auch nach gemischten `401`-/Transportfehlern,
sowie `502` als temporären Fehler behandeln. Befund, Umfang und Abnahmefälle stehen
im [M7-Plan](documentation/Migration-Tasks-Data-Portal-API.md#vorbereiteter-nächster-schritt-http-retries-vor-dem-dauerbetrieb-absichern).
Die Umsetzung ist offen; Planbasis ist Commit `644ead8`.

## Chronologischer Verlauf

- [x] 2026-12-01: Lokalen Dauerbetrieb über vier echte Zyklen beobachtet: erster Zyklus 14 Endpunkte / 16 Calls, danach je 5 schnelle Endpunkte / 5 Calls ohne erneuten Token- oder Fahrzeuglistenabruf – entspricht der Planung (≈ 2.100 Calls/Tag).

- [x] 2026-12-01: Dauerbetrieb (`polestar_mqtt.service`) umgesetzt und als Container- und `run_local.sh`-Standard eingebunden: MQTT vor API, eine persistente Verbindung mit Reconnect und erneutem `online`, gestaffeltes Polling (270 s / 1800 s, ≈ 2.100 geplante Calls/Tag), Budgetprüfung beim Start, Tageszähler `container/api_calls_today`, Zyklusfrist, stündliche Fahrzeugprüfung, 30-min-Pause bei Berechtigungsfehlern, unterbrechbare Wartezeiten, SIGTERM mit bestätigtem `offline`, Heartbeat-Healthcheck und `restart: unless-stopped`. Einmallauf in wiederverwendbare Schritte zerlegt (Verhalten unverändert) und mit klarer MQTT-Fehlermeldung. Ruff, 464 Unit- und 4 MQTT-Integrationstests erfolgreich; lokaler Dauerlauf gegen echte API und Mosquitto mit sauberem SIGTERM. Container-Abnahme bestanden: `healthy` nach 10 s, UID 999, erster Zyklus mit 16 Calls, `docker stop` mit Exit-Code 0 und retained `offline`.

- [x] 2026-12-01: Lokalen Einmallauf ausgewertet und Calls je Lauf nachgemessen: Abbruch mit `gaierror`, weil `MQTT_BROKER` in `.env_local` noch der Platzhalter `mqtt.example.local` war; die API-Abrufe liefen zuvor vollständig durch. `is-at-charge-location` lieferte `404 / DATA_NOT_AVAILABLE` (stützt die Web-Doku: nur Polestar 3). Ein Lauf braucht nachgemessen 17 Calls (16 mit `POLESTAR_MODEL="Polestar 2"`). Folgeaufgaben (Startreihenfolge, Fehlermeldung, gestaffeltes Polling, Modellliste) in M7 erfasst.

- [x] 2026-12-01: Abgleich mit der Data-Portal-Dokumentation umgesetzt (erster Teil): optionaler Modellfilter `POLESTAR_MODEL` über `x-supported-models`, Abbruch des Katalogabrufs bei fahrzeugbezogenem `403` (`AUTHZ_*`), `502`/`504` als temporäre Fehler, `Retry-After` oberhalb der Backoff-Grenze ohne Blockieren, höchstens ein 401-Token-Neubezug je Request und begrenzte Retries am Token-Endpunkt. Ruff und 436 Unit-Tests erfolgreich; lokaler API-Lauf mangels `.env`/`.env_local` nicht ausgeführt. Offene Punkte als M7-Ergänzungen erfasst.

- [x] 2026-10-10: Betriebsstatus und Offline-LWT im Einmallauf umgesetzt: gültiger Battery-Abrufzeitpunkt, redigierte Fehlercodes und Exception-Typen sowie Credential-Status. Ruff und 414 Unit-Tests, vier MQTT-Integrationstests einschließlich LWT nach Prozessabbruch und lokaler API-/MQTT-Lauf mit 278 bestätigten Publishes erfolgreich. Dauerlauf-Integration separat offen.

- [x] 2026-10-10: Separaten MQTT-Testbroker-Nachweis für den Einmallauf ergänzt und bestanden: drei Mosquitto-Integrationstests für retained Werte, Löschungen, geschützte Topics, Subscriber-Reconnect, Broker-Neustart und NoData-Erholung. Ruff und 405 Unit-Tests erfolgreich; lokaler API-/MQTT-Lauf bestätigt. Automatischer Publisher-Reconnect im Dauerbetrieb bleibt offen.

- [x] 2026-10-10: Container-Persistenzabnahme für M6.2 auf Commit `50d86d7` bestanden: UID-999-Schreibrechte, atomare Speicherung, Neustart, Sperre zwischen Containern, Wiederaufnahme nach SIGKILL und unverändertes Inventar bei schreibgeschütztem Mount. Letzten M6.2-Punkt geschlossen; separater Testbroker-Nachweis in M6.4 bleibt offen.

- [x] 2026-10-10: Retained-Bereinigung im Einmallauf umgesetzt: gebundenes Inventar v3, bestätigte Löschungen, Wiederaufnahme offener Vorgänge und Schutz von Diagnose-/Container-Topics. Ruff und 405 Tests erfolgreich; lokaler API-/MQTT-Lauf mit 270 bestätigten Publishes und einem NoData-Endpunkt. Erledigte M6.2-/QS-Aufgaben geschlossen; Container-Persistenzabnahme und Testbroker-Integration bleiben separat offen.

- [x] 2026-10-10: Aufgabenstatus der endpunktbezogenen MQTT-Diagnose korrigiert: Ausgabe und Schutzmechanismen im Einmallauf abgeschlossen; verbleibenden Schutz bei Retained-Bereinigung (M6.2) und Polling-Integration (M7) als separate offene Aufgaben erfasst.

- [x] 2026-10-10: HTTP-Fehlerausgaben um den betroffenen Endpunktpfad ergänzt; Fahrzeugkennung und Query-Parameter bleiben verborgen.

- [x] 2026-10-10: Legacy-Laufzeit, GraphQL-Schema/-Vorlage, alte Tests und Node-RED-Beispiel mit `git rm` entfernt. Startwege auf den Data-Portal-Einmallauf umgestellt; Löschdirektive in `AGENTS.md` verschärft. Alte Extraktions-/Login-TODOs entfallen, verbleibende Laufzeitaufgaben sind oben erfasst.

- [x] 2026-10-09: Beim TODO-Abgleich bestätigt: Legacy-TODO `report online/offline state on MQTT (DONE)` (`src/Polestar_2_MQTT.py:12`) ist bereits umgesetzt (Online-Meldung und Offline-LWT); durch die frühere MQTT-Statuserweiterung abgedeckt.
- [x] 2026-05-11 bis 2026-05-25: Lokale Laufzeit-/Konfigurationsführung überarbeitet.
- [x] 2026-04-30 bis 2026-05-25: MQTT-Status und Diagnose erweitert.
- [x] 2026-04-30 bis 2026-05-25: Auth- und Token-Fehlerbehandlung gehärtet.
- [x] 2026-04-24 bis 2026-05-25: GraphQL/API-Felder an API-Änderungen angepasst.
- [x] 2026-05-11: Test-Infrastruktur eingeführt.
- [x] 2026-04-30: Authentifizierung aus dem Monolith ausgelagert.
- [x] 2026-04-21: Lokale GraphQL-Overrides für Container-Betrieb eingeführt.
- [x] 2026-04-21: Projektbasis für Agenten und Doku eingeführt.
- [x] 2026-04-20: Einstiegspunkt abgesichert und GraphQL-Payloads aus dem Hauptskript ausgelagert.
