# Betrieb

## Start mit Docker
1. `docker-compose_example.yml` nach `docker-compose.yml` kopieren.
2. `.env.example` nach `.env` kopieren und Data-Portal-Zugangsdaten setzen.
3. `local-files/` für den Containerbenutzer (UID 999) beschreibbar machen.
4. Mit `docker compose up --build` das Image dieses Branches bauen und starten.

Der reguläre Start (`python -m polestar_mqtt.service`) pollt dauerhaft; die Vorlage
startet den Container mit `restart: unless-stopped` neu. Separate openWB-Weiterleitung
bleibt eine offene Migrationsaufgabe.

## Dauerbetrieb (Polling)

- Startreihenfolge: Konfiguration, OpenAPI-Katalog, Call-Budget und Mapping (lokal),
  Inventar-Sperre, MQTT-Verbindung, danach erst Token, Fahrzeugliste und Endpunkte.
  Ohne MQTT-Verbindung werden keine API-Calls ausgeführt.
- Gestaffeltes Polling: `battery`, `location`, `availability`, `exterior` und
  `parking-climatization` alle `POLESTAR_CYCLE` Sekunden (Standard 270), alle übrigen
  Endpunkte alle `POLESTAR_SLOW_CYCLE` Sekunden (Standard 1800, nie kürzer als
  `POLESTAR_CYCLE`). Das Token wird bis kurz vor Ablauf wiederverwendet,
  `/v1/vehicles` stündlich geprüft; dabei werden NoData-Endpunkte erneut versucht.
- Tageslimit: Der Start wird abgelehnt (Exit-Code 2), wenn die Intervalle mehr als
  80 % von 10.000 Calls je Tag einplanen. Jeder HTTP-Versuch einschließlich Retries
  wird gezählt und als `container/api_calls_today` publiziert; bei Erreichen des
  Limits pausiert der Dienst bis zum nächsten UTC-Tag (`last_error`:
  `daily_limit_reached`). Der Zähler ist nicht persistent.
- Zyklusfrist: Ein Zyklus ruft nach `POLESTAR_CYCLE` Sekunden keine weiteren Endpunkte
  ab; übersprungene Endpunkte bleiben für den nächsten Zyklus fällig.
- Fehler: Temporäre API-Fehler werden im nächsten schnellen Zyklus wiederholt.
  Fehlende Fahrzeugberechtigung, abgelehnte Zugangsdaten (`401`) und ungültige
  Token-Anfragen (`400`) pausieren den Abruf 30 Minuten; der Status bleibt per MQTT
  sichtbar. Unbestätigte MQTT-Publikationen werden im nächsten Zyklus fortgesetzt.
  Inventar- und Topic-Konfigurationsfehler beenden den Dienst.
- MQTT: Der erste Verbindungsaufbau wird alle 30 s mit verständlicher Meldung
  wiederholt (z. B. `MQTT broker host could not be resolved`); danach übernimmt paho
  den automatischen Reconnect. Nach einem Reconnect wird `connected = online`
  innerhalb von 60 s erneut publiziert.
- Shutdown: SIGTERM/SIGINT beenden Wartezeiten und Backoff sofort, publizieren
  bestätigt `offline` und trennen regulär. Laufende HTTP-Requests werden noch
  beendet (Timeout höchstens 30 s); die Vorlage setzt `stop_grace_period: 60s`.
- Healthcheck: Die Schleife schreibt mindestens minütlich einen Heartbeat nach
  `POLESTAR_HEALTH_FILE` (Standard `/tmp/polestar_mqtt.health`);
  `python -m polestar_mqtt.healthcheck` meldet ungesund, wenn er älter als
  15 Minuten ist (`POLESTAR_HEALTH_MAX_AGE`).
- Konsole: je Zyklus eine JSON-Zeile mit Zyklusnummer, Endpunkt-, Topic- und
  Fehleranzahl sowie Calls des Tages; keine Fahrzeugdaten.

## Lokaler Start
1. `.env` und `.env_local` aus den Beispiel-Dateien erzeugen und Werte anpassen.
2. `./run_local.sh` startet den Dauerbetrieb (Beenden mit Ctrl+C);
   `./run_local.sh runonce` führt einen Einmallauf aus.

`./run_local.sh auth-check` prüft ausschließlich den Token-Endpunkt.
`runonce-DataPortalAPI` und `soc-check` bleiben Aliase für den Einmallauf mit MQTT-Ausgabe.

## Relevante Umgebungsvariablen
- Data Portal: `POLESTAR_ACCOUNT_ID`, `POLESTAR_CLIENT_ID`,
  `POLESTAR_CLIENT_SECRET`, `POLESTAR_CLIENT_SECRET_EXPIRES_AT`, `POLESTAR_VIN`,
  optional `POLESTAR_MODEL` (z. B. `Polestar 2`; filtert Endpunkte nach `x-supported-models`)
- MQTT: `MQTT_BROKER`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASSWORD`, `MQTT_BASE_TOPIC`
- Polling: `POLESTAR_CYCLE`, `POLESTAR_SLOW_CYCLE`, `POLESTAR_HEALTH_FILE`
- Lokale Dateien: `POLESTAR_OPENAPI_FILE`, `MQTT_TOPIC_MAPPING_FILE`, `MQTT_TOPIC_STATE_FILE`

## Betriebschecks
- Einmallauf endet nach bestätigten MQTT-Publikationen mit Exit-Code 0.
- Dauerbetrieb: `docker inspect --format '{{.State.Health.Status}}' polestar2mqtt`
  und `container/api_calls_today` prüfen.
- Logs prüfen: `docker compose logs polestar2mqtt`.
- Bei Loginfehlern Data-Portal-Credentials und Ablaufdatum prüfen.
- Bei MQTT-Fehlern Broker-Adresse, Port und Authentifizierung prüfen.
- Bei Inventarfehlern Schreibrechte des Zustandsverzeichnisses prüfen.

## MQTT-Betriebsstatus des Einmallaufs

Der Dauerbetrieb verwendet dieselben Topics, publiziert sie in jedem Zyklus neu und
ergänzt `api_calls_today` (API-Calls des aktuellen UTC-Tages) sowie den Fehlercode
`daily_limit_reached`. Er verbindet sich vor dem API-Abruf mit MQTT; `online` steht
dort für den laufenden Dienst, `offline` für beendeten Dienst oder Verbindungsverlust.

Alle folgenden Topics liegen unter `<MQTT_BASE_TOPIC>/container`, werden mit
QoS 1 und Retain veröffentlicht und bleiben außerhalb des Telemetrie-Inventars.

| Topic | Bedeutung |
| --- | --- |
| `connected` | `online` nach MQTT-Verbindungsaufbau; bestätigt `offline` vor normalem Disconnect. Bei Verbindungsverlust veröffentlicht der Broker das vor CONNECT konfigurierte `offline`-LWT. |
| `last_update` | ISO-8601 in UTC (`Z`): Zeitpunkt des letzten fachlich gültigen Battery-Abrufs. Bei ungültiger Battery oder API-Ausfall unverändert; weder Messzeit noch Zustellbestätigung. |
| `last_error` | Aktive lokale Fehlercodes, durch Semikolon getrennt; ohne Fehler leere Payload zum Löschen des vorherigen retained Fehlers. |
| `last_exception` | Ausschließlich Exception-Klassennamen, keine Exception-Texte, HTTP-Bodies, Credentials oder Fahrzeugkennungen; wird nach fehlerfreiem Abruf geleert. |
| `credentials/client_secret_expires_at` | Konfigurierter Ablaufzeitpunkt als ISO-8601 in UTC. |
| `credentials/client_secret_days_remaining` | Nicht negative Anzahl verbleibender voller Tage. |
| `credentials/client_secret_status` | `ok`, `warning`, `critical` oder `expired` gemäß bestehendem Ablaufmonitor. |

Fehlerpriorität: `publication_failed` vor `api_failed` (Token-/Fahrzeuglistenfehler)
oder `api_partial` (einzelne Endpunkte), danach `credential_expired` beziehungsweise
`credential_expiring` und gegebenenfalls `source_time_unknown`. Alle aktiven Ursachen
bleiben sichtbar. Ab 14 verbleibenden Tagen erscheint die Credential-Warnung auch
im Fehlerstatus; ein erfolgreicher Battery-Abruf löscht sie nicht. Fehlende Quellzeit
bedeutet unbekannte Messzeit und verhindert keinen gültigen Abrufzeitpunkt.
Detaillierte Endpunktfehler stehen weiterhin im jeweiligen `log`-Unterbaum.

Der Einmallauf liest zunächst die API und verbindet sich danach mit MQTT. Auch ein
Token-/Fahrzeuglistenfehler wird anschließend als Betriebsstatus veröffentlicht,
sofern MQTT erreichbar ist. `online` bezeichnet daher die MQTT-Publikationsphase;
die MQTT-Verbindung vor dem API-Abruf wird erst mit M7 eingeführt. Ungültige lokale
Konfiguration, Inventar- oder Topic-Konflikte können den Lauf vor MQTT beenden.
Bei Publikationsfehlern wird die Fehlerausgabe versucht; ohne erreichbaren Broker
ist keine Zustellung garantiert. Kann `offline` nicht bestätigt werden, wird die
Verbindung ohne reguläres MQTT-DISCONNECT geschlossen, damit das LWT wirksam bleibt.

Ein abgeschlossener Einmallauf steht erwartungsgemäß auf `offline`. Ein neuer Lauf
veröffentlicht Status und Credential-Werte erneut. Automatischer Reconnect,
Signalbehandlung, tägliche Prüfungen im Dauerbetrieb und openWB-Fehlerpriorisierung
bleiben in M6.3/M7 offen. Der Einmallauf vergleicht keine Quellzeit-Historie.
