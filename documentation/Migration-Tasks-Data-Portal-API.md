# Tasks: Migration auf die offizielle Polestar Data Portal API

Diese Taskliste setzt das [MVP-Konzept](MVP-offizielle-Data-Portal-API.md) für Login, OpenAPI-gesteuerte Lesezugriffe, dynamische MQTT-Ausgabe und die besondere SoC-Verarbeitung um. Die Reihenfolge berücksichtigt technische Abhängigkeiten. M8 liefert den funktionalen End-to-End-Nachweis; abgeschlossen ist die Migration nach der anschließenden Bereinigung in M9. M10 ergänzt danach optional die Home-Assistant-Autokonfiguration und blockiert den MVP-Abschluss nicht.

**QS-Ergänzungen vom 17.09.2026:** Dokumentierte Fortschritte und Nachweise bleiben
erhalten; ergänzende Prüfungen werden als neue offene Aufgaben geführt. Für die
Telemetrie gilt die bewusst angepasste Zielsetzung: Topics entstehen dynamisch
aus der API-Antwort. Eine Rückwärtskompatibilität zu Legacy-Telemetrie-Topics wird
nicht zugesichert. Ein optionales Beispiel-Mapping erleichtert Anwendern den
Übergang und wird nicht automatisch aktiviert. Diese Entscheidung ersetzt die
abweichende Kompatibilitätszusage im bisherigen MVP-Konzept; die separat
verwaltete Betriebs- und Statusschnittstelle bleibt erhalten.

## M0 – API-Zugang und Annahmen verifizieren

**Priorität:** Blocker  
**Abhängigkeiten:** keine

- [x] Gültige `clientId`, `clientSecret`, Account-ID und autorisierte VIN bereitstellen.
- [x] Ablaufdatum des Client Secrets dokumentieren.
- [x] Klären, ob die dokumentierte Basis-URL der vorgesehene produktive Endpunkt oder nur eine Sandbox ist.
- [x] `POST /token` mit Scope `pdp-telemetry/battery` manuell testen.
- [x] `GET /v1/vehicles` mit Token und `x-client-id` testen.
- [x] Battery-Endpunkt mit einer autorisierten VIN testen.
- [x] Bestätigte Erfolgsantworten redigiert und Fehlerantworten schema-konform als Test-Fixtures festhalten; keine Credentials oder Tokens einchecken.

**Abnahme:** Token, Fahrzeugliste und SoC lassen sich mit den vorgesehenen Credentials abrufen; offene Abweichungen zur OpenAPI-Spezifikation sind dokumentiert.

**Smoke-Test vom 16.09.2026:** `/token`, `/v1/vehicles` und der Battery-Endpunkt antworteten jeweils mit HTTP 200. Der Token ist vom Typ `Bearer` und 3.600 Sekunden gültig. Ein Fahrzeug wurde als autorisiert gemeldet, die lokal konfigurierte VIN war darin enthalten und die Battery-Antwort enthielt einen numerischen SoC sowie einen Quellzeitstempel. Credentials, Token, VIN und Messwert wurden nicht im Dokument gespeichert.

**Endpunkt-Klassifizierung vom 17.09.2026:** Die bereitgestellte OpenAPI-Spezifikation bezeichnet die API ausdrücklich als „EU Data Act Developer Portal Sandbox“ und führt unter `servers` ausschließlich `https://pc-api.polestar.com/eu-north-1/data-portal/m2m` auf. Ein separater Produktions-Endpunkt ist nicht dokumentiert. Für den MVP wird daher dieser erfolgreich getestete, offiziell angegebene Sandbox-Endpunkt verwendet und über `POLESTAR_API_BASE_URL` konfigurierbar gehalten. Vor einem späteren Produktionsrelease ist erneut zu prüfen, ob Polestar einen separaten Produktions-Endpunkt veröffentlicht hat.

**Fixtures vom 17.09.2026:** Die beim erfolgreichen Smoke-Test bestätigten Antwortstrukturen für Token, Fahrzeugliste und Battery sind unter `tests/fixtures/data_portal` mit ausschließlich synthetischen Werten abgelegt. Die Fehler-Fixtures wurden ohne absichtlich ausgelösten Live-Fehler aus den OpenAPI-Fehlerschemas erzeugt und entsprechend gekennzeichnet. Es wurden keine echten Credentials, Tokens, VINs, Request-IDs oder Messwerte gespeichert.

## M1 – Projektstruktur und Testbasis vorbereiten

**Priorität:** Hoch
**Abhängigkeiten:** keine

- [x] Zielstruktur mit getrennten Modulgrenzen für Konfiguration, Polestar-API, MQTT-Publisher und Programmsteuerung anlegen; die Implementierungen werden in M2 sowie M4–M7 schrittweise aus dem Monolithen übernommen.
- [x] Einen HTTP-Client über `requests.Session` kapseln.
- [x] Test-Framework und HTTP-Mocking in `src/requirements.txt` beziehungsweise separaten Development-Abhängigkeiten ergänzen.
- [x] Unit-Test-Struktur anlegen.
- [x] Sicherstellen, dass alle Tests ohne echten Netzwerkzugriff ausführbar sind.

**Abnahme:** Ein minimaler Testlauf funktioniert lokal und verändert das Laufzeitverhalten noch nicht.

**Upstream-Abgleich vom 17.09.2026:** Der zwischenzeitlich nach `main` aufgenommene
Legacy-Refactor (`src/auth.py`, `src/graphql_queries.py`, zentrale Tests unter `tests/`)
bleibt bis zur finalen Umschaltung erhalten. Die Data-Portal-Implementierung bleibt
im separaten Package `src/polestar_mqtt/`. Testkonfiguration und Dev-Abhängigkeiten
werden ausschließlich zentral über `pytest.ini` und `requirements-dev.txt` im
Repository-Root gepflegt.

## M2 – Neue Konfiguration implementieren

**Priorität:** Hoch  
**Abhängigkeiten:** M1

- [x] Neue Pflichtvariablen einführen:
  - [x] `POLESTAR_CLIENT_ID`
  - [x] `POLESTAR_CLIENT_SECRET`
  - [x] `POLESTAR_CLIENT_SECRET_EXPIRES_AT`
  - [x] `POLESTAR_ACCOUNT_ID`
  - [x] `POLESTAR_VIN`
- [x] `POLESTAR_API_BASE_URL` mit der dokumentierten M2M-URL als Default ergänzen.
- [x] Bestehende MQTT-, openWB-, Zeitzonen- und Polling-Konfiguration übernehmen.
- [x] Alle Pflichtwerte beim Start validieren.
- [x] VIN-Format, positives Polling-Intervall und Ablaufdatum im Portalformat `YYYY-MM-DD` validieren.
- [x] Ein Polling-Intervall unter 10 Sekunden ablehnen.
- [x] Secret und andere vertrauliche Werte in Fehlern und Logs redigieren.
- [x] Unit-Tests für gültige, fehlende und ungültige Konfiguration ergänzen.

**Abnahme:** Ungültige Konfiguration beendet den Start mit einer verständlichen Meldung; kein geheimer Wert erscheint im Log.

## M3 – Client-Secret-Ablauf überwachen

**Priorität:** Hoch  
**Abhängigkeiten:** M2

- [x] `POLESTAR_CLIENT_SECRET_EXPIRES_AT` zeitzonensicher in UTC parsen.
- [x] Das Portal-Datum `YYYY-MM-DD` beim Einlesen verbindlich um `00:00:00` und die über `TZ` konfigurierte Zeitzone ergänzen.
- [x] Verbleibende volle Tage berechnen.
- [x] Statusmodell implementieren:
  - [x] `ok`: mehr als 30 Tage
  - [x] `warning`: 30 bis 8 Tage
  - [x] `critical`: 7 Tage bis unmittelbar vor den Ablaufzeitpunkt
  - [x] `expired`: Ablaufzeitpunkt erreicht
- [x] Warnungen bei 30, 14, 7, 3, 1 und 0 Tagen erzeugen.
- [x] Warnungen je Schwelle während einer Prozesslaufzeit entprellen.
- [x] Credential-Status beim Start und danach mindestens täglich prüfen.
- [x] Unit-Tests für alle Status- und Warnschwellengrenzen ergänzen.

**Abnahme:** Ablaufstatus und Warnungen sind deterministisch testbar; das Client Secret selbst wird nie ausgegeben.

## M4 – OAuth2 TokenProvider implementieren

**Priorität:** Hoch  
**Abhängigkeiten:** M1, M2

- [x] `POST /token` mit `clientId`, `clientSecret` und minimalem Battery-Scope implementieren.
- [x] JSON- oder Form-Encoding bewusst auswählen und testen.
- [x] `accessToken`, `expiresIn` und `tokenType` validieren.
- [x] Token ausschließlich im Speicher halten.
- [x] Ablaufzeit monoton berechnen und 60 Sekunden Sicherheitsmarge berücksichtigen.
- [x] Vor Ablauf automatisch ein neues Token per Client-Credentials-Flow beziehen.
- [x] Keinen Refresh-Token-Flow implementieren.
- [x] Connect- und Read-Timeouts setzen.
- [x] Fehlerantworten redigiert in eigene Exception-Typen überführen.
- [x] Unit-Tests für Erfolg, ungültige Antwort, `400`, `401`, `500`, `502`, `503` und Timeout ergänzen.

**Abnahme:** Token werden wiederverwendet und rechtzeitig ersetzt; Secrets und Access Tokens erscheinen nicht im Log.

## M4A – Containerisierter Auth-only-QS-Check

**Priorität:** Blocker vor M5  
**Abhängigkeiten:** M2, M4

Dieser Zwischenstand weist die Anmeldung mit dem neu implementierten Code nach, bevor Fahrzeug- oder Telemetrie-Endpunkte entwickelt werden.

- [x] Einen separaten Einstiegspunkt `python -m polestar_mqtt.auth_check` implementieren.
- [x] Ausschließlich Konfiguration laden und `POST /token` über den neuen `TokenProvider` ausführen.
- [x] Keine Fahrzeug-, Battery-, MQTT- oder openWB-Verbindung aufbauen.
- [x] Bei Erfolg nur eine redigierte Zusammenfassung ausgeben: HTTP-Erfolg, Token-Typ und `expiresIn`; niemals Client Secret oder Access Token.
- [x] Für Erfolg Exit-Code 0 und für Konfigurations-, Authentifizierungs- oder Transportfehler einen Exit-Code ungleich 0 liefern.
- [x] Den Auth-only-Check lokal mit echten Credentials ausführen:

  ```sh
  ./run_local.sh auth-check
  ```

- [x] Den Check mit den lokalen, ignorierten Credentials containerisiert ausführen:

  ```sh
  docker compose build polestar2mqtt
  docker compose run --rm polestar2mqtt python -m polestar_mqtt.auth_check
  ```

- [x] Im Testprotokoll nur Zeitpunkt, Ergebnis, Token-Typ und Laufzeit festhalten.

**Abnahme:** Der neu gebaute Container bezieht mit den lokalen Credentials über den neuen Code erfolgreich einen Access Token und beendet sich mit Exit-Code 0, ohne einen fachlichen API-Endpunkt aufzurufen oder vertrauliche Werte auszugeben. Erst danach beginnt M5.

**Auth-only-QS-Nachweis vom 17.09.2026:** Das Image wurde lokal neu gebaut und
`python -m polestar_mqtt.auth_check` im Container mit den ignorierten lokalen
Credentials ausgeführt. Ergebnis: erfolgreich, Token-Typ `Bearer`, Laufzeit
3.600 Sekunden, Exit-Code 0. Es wurden weder Access Token noch Client Secret,
VIN oder fachliche Fahrzeugdaten ausgegeben; Fahrzeug-, Battery-, MQTT- und
openWB-Endpunkte wurden nicht aufgerufen.

Zusätzlich wurde derselbe Auth-only-Check außerhalb des Containers über
`./run_local.sh auth-check` mit `.env` und `.env_local` ausgeführt. Ergebnis:
erfolgreich, Token-Typ `Bearer`, Laufzeit 3.600 Sekunden, Exit-Code 0. Auch
dieser Lauf rief ausschließlich `POST /token` auf.

## M5 – Data-Portal-Client für Fahrzeuge und Battery implementieren

**Priorität:** Hoch  
**Abhängigkeiten:** M4A

- [x] Gemeinsame Header mit Bearer Token, `x-client-id` und `Accept: application/json` erzeugen.
- [x] `GET /v1/vehicles` implementieren.
- [x] Konfigurierte VIN gegen die autorisierte Fahrzeugliste prüfen.
- [x] `GET /v1/vehicles/{vin}/telemetry/battery` implementieren.
- [x] VIN als Pfadparameter sicher behandeln.
- [x] `data.batteryChargeLevelPercentage` extrahieren und als numerischen Wert von 0 bis 100 validieren.
- [x] Optionale bzw. fehlende Telemetriefelder korrekt behandeln.
- [x] Antwort-VIN gegen die konfigurierte VIN validieren.
- [x] Quellzeitstempel aus `data.timestamp.seconds` und `nanos` verarbeiten, sofern vorhanden.
- [x] Bei `401` genau einmal ein neues Token holen und den Request wiederholen.
- [x] `400`, `403`, `404`, `429`, `500` und `503` fachlich unterscheiden.
- [x] Exponentielles Backoff mit Jitter für temporäre Fehler vorsehen und `Retry-After` beachten.
- [x] Unit-Tests für alle Erfolgs-, Daten- und Fehlerfälle ergänzen.

**Abnahme:** Eine autorisierte VIN liefert einen validierten SoC; ungültige oder fehlende Daten werden nicht als erfolgreicher Messwert ausgegeben.

**M5-QS-Nachweis vom 17.09.2026:** Ruff und die vollständige automatisierte
Testsuite liefen mit 138 erfolgreichen Tests durch. Der sichere SoC-Check wurde
anschließend lokal und mit dem frisch gebauten Container gegen die Data Portal
API ausgeführt. Beide Läufe bestätigten eine autorisierte VIN und denselben, am
realen Fahrzeug verifizierten SoC. Credentials, Token, VIN und Messwert werden
in diesem Nachweis nicht gespeichert.

## M5B – OpenAPI-gesteuerter Endpoint-Katalog und generischer Abruf

**Priorität:** Hoch
**Abhängigkeiten:** M5

Ziel ist, die dokumentierten lesenden Fahrzeugendpunkte nicht einzeln im Code
zu verdrahten. Die OpenAPI-Spezifikation liefert Pfade, erforderliche Scopes und
Metadaten; der Client arbeitet daraus einen validierten Endpoint-Katalog ab.

- [x] Die versionierte Spezifikation aus dem Repository-Root nach `api/Polestar_DataPortalAPI.json` verschieben und beim Image-Build als gebündelten Fallback mitnehmen.
  - 2026-10-09: Container-Nachweis auf Basis von Commit `c3e86e9` erfolgreich.
    `docker build -t polestar2mqtt:openapi-bundle-check .` endete mit Exit-Code 0.
    Im Image ist `/app/api/Polestar_DataPortalAPI.json` unter dem voreingestellten
    Benutzer UID 999 lesbar und als JSON mit OpenAPI-Version `3.1.0` parsebar.
    SHA-256 stimmt mit der Repository-Datei überein:
    `7d06fd8d0a0e9a85a493abb0ea6d2ab5109ba11a6aa521a14a0c6cbca01f4b5d`.
    Der Prüfcontainer lief ohne Netzwerk, Mounts oder Credentials mit
    schreibgeschütztem Dateisystem und Exit-Code 0; die Anwendung wurde dabei
    nicht gestartet. Der zuvor fehlende Docker-Daemon wurde gestartet.
  - 2026-10-09: Spezifikation unverändert verschoben und im
    Dockerfile die Kopie nach `/app/api/Polestar_DataPortalAPI.json` ergänzt.
    JSON-Syntax und Bytegleichheit gegenüber der bisherigen versionierten Datei
    sind geprüft. Der Image-Build konnte wegen eines nicht erreichbaren
    Docker-Daemons (fehlender Socket) zunächst nicht ausgeführt werden;
    der nachgeholte Abnahmenachweis steht oben.
- [x] Optional `/local-files/Polestar_DataPortalAPI.json` als lokale Aktualisierung verwenden; fehlt sie, gilt die gebündelte Spezifikation. Eine Aktualisierung ist ein bewusster administrativer Vorgang, kein automatischer Download zur Laufzeit.
  - 2026-10-09: `POLESTAR_OPENAPI_FILE` und `select_openapi_file()` implementiert.
    Lokale Dateien haben Vorrang; ausschließlich fehlende Dateien erlauben den
    gebündelten Fallback. Fehler beim Dateistatus-Zugriff, Verzeichnisse und
    defekte Symlinks werden ohne Pfadausgabe abgelehnt. Die Inhaltsprüfung und
    Einbindung beim Start bleiben dem folgenden Schritt vorbehalten.
    `./run_tests.sh` bestand mit Ruff, 261 Tests und Exit-Code 0 einschließlich
    des vom Skript gestarteten Legacy-Einmallaufs. Nach lokalem Test wurde das
    Image neu gebaut; Fallback und lokaler Override wurden unter UID 999 ohne
    Netzwerk mit einer synthetischen Datei im temporären Container-Dateisystem
    geprüft (Exit-Code 0). Der Legacy-Lauf prüft nicht die neue Dateiauswahl.
- [x] OpenAPI-Datei beim Containerstart einmal laden und Syntax, OpenAPI-Version sowie benötigte Strukturen validieren; Änderungen werden erst nach einem Container-Neustart wirksam.
  - 2026-10-09: `load_openapi_document()` prüft UTF-8-JSON, OpenAPI `3.1.x`,
    erforderliche Info-Felder, Pfad-/Operations-/Antwortobjekte und den Objekttyp
    optionaler `components`. Doppelte Schlüssel und JSON-Sonderkonstanten werden
    abgelehnt. Der Data-Portal-Einmallauf lädt genau einmal vor Netzwerkzugriffen;
    Dateifehler liefern Exit-Code 2. Der Snapshot bleibt nach Dateiänderung stabil.
    Der dauerhafte Start-/Polling-Ablauf und der Wechsel des noch aktiven
    Legacy-Container-Einstiegspunkts folgen in M7/M8; keine vollständige
    OpenAPI-Schemavalidierung oder Endpoint-Katalogisierung in diesem Schritt.
    `./run_tests.sh`: Ruff, 284 Tests und zusätzlicher Legacy-Einmallauf erfolgreich,
    Exit-Code 0. Danach `./run_local.sh runonce-DataPortalAPI`: API erfolgreich,
    MQTT bestätigt, Exit-Code 0. Anschließend Loader im neu gebauten Image ohne
    Netzwerk geprüft: Fallback, lokale Datei, stabiler Snapshot und Ablehnung
    ungültigen JSONs erfolgreich, Exit-Code 0. Keine Fahrzeugdaten protokolliert.
- [x] Ausschließlich `GET`-Operationen unter `/v1/vehicles/{vin}/telemetry/` und `/v1/vehicles/{vin}/charging/` in den Endpoint-Katalog aufnehmen. Token-, Fahrzeuglisten-, Schreib- und unbekannte Pfade bleiben explizite Programmlogik beziehungsweise werden abgelehnt.
  - 2026-10-09: Implementiert mit `build_endpoint_catalog()` und Startprüfung im
    Data-Portal-Einmallauf. Der sortierte Katalog enthält ausschließlich sichere
    GET-Pfadtemplates; Token und Fahrzeugliste bleiben explizite Programmlogik,
    Schreiboperationen werden ausgeschlossen. Unbekannte Pfade, weitere
    Platzhalter, Prozentkodierung, Punktsegmente, Query/Fragment, Backslashes
    und indirekte Pfad-/Operationsreferenzen werden abgelehnt. Metadaten und
    generische Abrufe bleiben separate Schritte.
    Ruff und 307 Tests über `./run_tests.sh` erfolgreich (Exit-Code 0);
    anschließend lokaler Data-Portal-Einmallauf mit erfolgreicher API-Abfrage
    und bestätigtem MQTT-Publish (Exit-Code 0). Das aktualisierte Image wurde
    erfolgreich gebaut. Der Container-Katalogtest wurde im Berechtigungsdialog
    abgelehnt und nicht ausgeführt. Gemäß der anschließend präzisierten
    Testregel in `AGENTS.md` genügt für diesen Schritt der erfolgreiche lokale
    Nachweis; ein zusätzlicher Container-Test ist hier nicht erforderlich.
- [x] Die `servers`-URL einer ausgetauschten Spezifikation niemals ungeprüft als Request-Ziel übernehmen; die validierte `POLESTAR_API_BASE_URL` bleibt maßgeblich.
  - 2026-10-09: Vorgesehene Skriptprüfungen nachgeholt: `./run_tests.sh` mit Ruff,
    322 bestandenen Tests und abgeschlossenem Legacy-Einmallauf (Exit-Code 0).
    Anschließend `./run_local.sh runonce-DataPortalAPI` erfolgreich: API-Abfrage
    und MQTT-Veröffentlichung bestätigt, Exit-Code 0. Schritt lokal abgenommen.
  - 2026-10-09: API-Basisvalidierung in Konfiguration und HTTP-Client ergänzt:
    HTTPS mit Host und gültigem optionalem Port; keine eingebetteten Zugangsdaten,
    Query, Fragmente, Whitespace oder Backslashes. Regressionstest bestätigt,
    dass `servers` auf Dokument-, Pfad- und Operationsebene die Ziele von Token-,
    Fahrzeuglisten- und Battery-Abrufen nicht überschreiben.
    Der angeforderte `./run_tests.sh`-Lauf mit Netzwerkzugriff wurde im
    Berechtigungsdialog abgelehnt. Ersatzweise Ruff und vollständiges pytest mit
    vorhandener `.venv` ohne Netzwerk ausgeführt: 322 Tests erfolgreich, Exit-Code 0.
    Die anschließende Abnahme über die vorgesehenen Skripte ist oben dokumentiert.
- [x] Je Operation Pfadtemplate, fachlichen Topic-Wurzelpfad, `x-required-scopes`, Beschreibung und optionale `x-supported-models` erfassen; `{vin}` ausschließlich über die vorhandene VIN-Validierung und sichere Pfadkodierung einsetzen.
  - 2026-10-10: Unveränderliche `Endpoint`-Einträge mit validierten Metadaten
    implementiert. Beschreibung fällt auf `summary` zurück; Modellangaben
    bleiben Hinweise ohne Filterwirkung. `request_path()` verwendet die
    bestehende VIN-Regel, Normalisierung und URL-Kodierung; ungültige VINs und
    Templates werden ohne Ausgabe vertraulicher Werte abgelehnt.
    `./run_tests.sh`: Ruff, 349 Tests und Legacy-Einmallauf erfolgreich,
    Exit-Code 0. Anschließend `./run_local.sh runonce-DataPortalAPI`: API-Abfrage
    und MQTT-Veröffentlichung bestätigt, Exit-Code 0. Scope-Aggregation und
    generische Requests bleiben separate Schritte; kein Container-Build.
- [x] Alle für sämtliche katalogisierten Endpunkte benötigten Scopes deduplizieren, deterministisch sortieren und als leerzeichenseparierten Scope-String beim Token-Endpunkt anfordern.
  - 2026-10-10: Scope-Satz des vollständigen Katalogs wird einmal beim Start
    gebildet und dem TokenProvider übergeben. Automatische Erneuerung und
    Wiederholung nach `401` verwenden denselben String. Auth-only-/SoC-Diagnosen
    behalten ihren Battery-Scope. `./run_tests.sh`: Ruff, 353 Tests und
    Legacy-Einmallauf erfolgreich, Exit-Code 0. Lokaler Data-Portal-Einmallauf
    über `./run_local.sh runonce-DataPortalAPI` mit vollständigem Scope-Satz:
    API erfolgreich, MQTT bestätigt, Exit-Code 0. Kein Container-Build.

**Vorgabe vom 2026-10-10:** Immer alle erlaubten GET-Endpunkte des Katalogs
berücksichtigen, einschließlich Location. Die zuvor geplante optionale
Endpunktauswahl/Ausschlussliste entfällt; `POLESTAR_API_ENDPOINTS` wird nicht
eingeführt. Modellhinweise bewirken keinen automatischen Ausschluss.
Die spätere Präzisierung erlaubt ausschließlich einen dynamischen Ausschluss
während der aktuellen Client-/Prozesslaufzeit aufgrund einer API-Fehlermeldung
passend zu `No .* data is available for this vehicle`; kein persistentes Mapping.
- [x] Einen generischen GET-Abruf implementieren und den Endpoint-Katalog pro Polling-Zyklus sequenziell abarbeiten, ohne pro dokumentiertem Endpunkt eine eigene Client-Methode anzulegen.
  - 2026-10-10: Lokale Abnahme nach Fehlerisolation erfolgreich: alle
    Katalogeinträge abgerufen; `/charging/is-at-charge-location` weiterhin 404,
    gültige Battery-Antwort dennoch per MQTT bestätigt. Einmallauf meldet
    `partial` mit einem fehlgeschlagenen Endpunkt, Exit-Code 0. Ruff und
    364 Tests über `./run_tests.sh` erfolgreich. Dauerhaftes Polling bleibt M7.
  - 2026-10-10: Fehler eingegrenzt: Der erneute lokale Data-Portal-Lauf meldet
    ausschließlich für `/charging/is-at-charge-location` HTTP 404. Die übrigen
    Katalogabrufe lieferten JSON-Objekte; das ist noch keine fachliche Validierung
    aller Antworten. Die API-Ursache des 404 ist nicht abschließend geklärt.
    Die aktuelle Weitergabe des ersten Fehlers verhindert danach auch die
    Battery-Veröffentlichung. Sichere Diagnose für Endpunkt, Exception-Typ und
    HTTP-Status ergänzt; keine VIN, Tokens oder Antwortdaten ausgegeben.
    `./run_tests.sh`: Ruff und 360 Tests erfolgreich, Exit-Code 0. Lokaler
    Data-Portal-Lauf weiterhin Exit-Code 1. Der synthetische neue Endpunkt im
    Unit-Test wird vollständig von `requests_mock` beantwortet; Netzwerkzugriffe
    sind dort gesperrt. Die Test-VIN hat keinen Bezug zum Live-404.
  - 2026-10-10: `get_endpoint()` und `get_catalog()` implementiert und im
    Data-Portal-Einmallauf eingebunden. Alle Katalogeinträge werden sequenziell
    über den bestehenden autorisierten Transport abgerufen. Antworten bleiben
    nach Pfadtemplate zugeordnet. Bei API-/Antwort-/Tokenfehlern werden die
    übrigen Endpunkte noch abgerufen, danach wird der erste Fehler gemeldet.
    Veröffentlichung von Teilerfolgen und generische MQTT-Ausgabe bleiben
    separate Schritte; der dauerhafte Polling-Ablauf folgt in M7.
    `./run_tests.sh`: Ruff, 360 Tests und Legacy-Einmallauf erfolgreich,
    Exit-Code 0. `./run_local.sh runonce-DataPortalAPI`: Katalogdurchlauf beendet,
    danach `DataPortalNotFoundError` (API-404), Exit-Code 1; MQTT nicht erreicht.
    Keine erfolgreiche Live-Abnahme; Checkbox bleibt vorerst offen. Kein
    Container-Build und keine Fahrzeugdaten im Nachweis gespeichert.
- [x] Erfolgreiche Antworten je Endpunkt unter einer aus dem Pfad abgeleiteten Wurzel publizierbar machen, beispielsweise `/telemetry/battery` unter `<base>/telemetry/battery`; `data` und `meta` bleiben Bestandteil des dynamischen Baums.
  - 2026-10-10: Generische Veröffentlichung aller erfolgreichen Katalogantworten
    mit QoS 1, Retain und bestätigter Zustellung implementiert. Topic-Namen und
    Kollisionen zwischen Endpunkten bzw. mit Mapping-Zielen werden vor MQTT
    geprüft. Bestehendes CSV-Mapping bleibt auf Battery bezogen. Ungültige
    Battery-Antworten werden ausgelassen und blockieren andere Ausgaben nicht.
    Ohne publizierbare Daten Exit-Code 1; sonst bei Endpunktfehlern `partial`.
    `./run_tests.sh`: Ruff, 367 Tests und Legacy-Einmallauf erfolgreich,
    Exit-Code 0. `./run_local.sh runonce-DataPortalAPI`: 243 Topics bestätigt,
    ein Endpunkt mit HTTP 404, Teilbetrieb erfolgreich, Exit-Code 0.
    Endpunktbezogenes Inventar und Retained-Bereinigung bleiben M6.2 vorbehalten.
- [ ] Fehler je Endpunkt isolieren: Ein nicht unterstützter oder vorübergehend fehlerhafter Endpunkt darf andere Endpunkte desselben Zyklus nicht blockieren. Retained-Bereinigung nur für einen fachlich erfolgreich und gültig verarbeiteten Endpunkt ausführen.
  - 2026-10-10: Endpunktbezogenes Topic-Inventar in `b6896ba` umgesetzt.
    Nach bestätigter Veröffentlichung wird nur der jeweilige Endpunktbestand
    atomar ersetzt; API-Fehler und nicht bestätigte Publishes erhalten dessen
    vorherigen Bestand. Bereits bestätigte andere Endpunkte bleiben gespeichert.
    Formatversion 1 wird ohne geratene Zuordnung als `unassigned_topics` erhalten;
    beschädigte Inventare stoppen vor Netzwerkzugriffen. Unveränderte Mengen
    werden nicht erneut geschrieben. `./run_tests.sh`: Ruff, 390 Tests und
    Legacy-Einmallauf erfolgreich, Exit-Code 0. Anschließender lokaler Lauf
    `./run_local.sh runonce-DataPortalAPI` auf Commit `b6896ba`: 243 Topics
    bestätigt, ein Endpunkt mit `404 DATA_NOT_AVAILABLE`, Exit-Code 0.
    Retained-Löschung, Broker-/Instanzzuordnung und vollständige
    Absturz-Wiederaufnahme bleiben in M6.2 offen; kein Container-Test.
  - 2026-10-10: Abruffehler werden getrennt von erfolgreichen Antworten
    zurückgegeben und verhindern keine gültige Battery-Veröffentlichung mehr.
    Teilbetrieb wird ausdrücklich als `partial` samt Fehleranzahl gemeldet.
    Fehlende/ungültige Battery-Daten verhindern MQTT und Inventaränderungen.
    Tests für 404, 403, ungültiges JSON und fehlgeschlagenen Battery-Abruf;
    `./run_tests.sh`: Ruff, 364 Tests und Legacy-Einmallauf erfolgreich,
    Exit-Code 0. `./run_local.sh runonce-DataPortalAPI`: Teilbetrieb mit
    bestätigtem MQTT-Publish, Exit-Code 0. Generische Veröffentlichung und
    endpunktbezogene Retained-Bereinigung bleiben offen; daher ist die gesamte
    Checkbox noch nicht abgeschlossen.
- [ ] `404 DATA_NOT_AVAILABLE`, modellabhängig nicht unterstützte Endpunkte und temporäre Transport-/Serverfehler getrennt behandeln; `x-supported-models` nur als Hinweis verwenden, solange das Fahrzeugmodell nicht verlässlich bekannt ist.
  - 2026-10-10: Jeder HTTP-Fehlerbody wird ausgewertet und redigiert als
    `httpstatus / code: message` ausgegeben, einschließlich Retry-Antworten und
    OAuth-Fehlern. Meldungen passend zu `No .* data is available for this vehicle`
    schließen ausschließlich den betroffenen Fahrzeugpfad im laufenden Client
    aus, unabhängig vom Fehlercode; weitere Requests und Retries entfallen.
    Kein persistenter Ausschluss und keine konfigurierbare Endpunktauswahl.
    Ein neuer Prozess versucht wieder alle Endpunkte. `./run_tests.sh`: Ruff,
    376 Tests und Legacy-Einmallauf erfolgreich, Exit-Code 0. Lokaler
    Data-Portal-Lauf zeigt den vollständigen redigierten 404-Text und bestätigt
    MQTT im Teilbetrieb, Exit-Code 0. Wiederholte Katalogdurchläufe, neue
    Client-Instanz, nicht passende Meldungen und Redigierung sind unit-getestet.
    Weitere fachliche Unterscheidungen bleiben offen.
  - 2026-10-10: Mit temporärem Diagnosemodus
    `./run_local.sh debug-DataPortalAPI` bestätigt: Der 404 von
    `/charging/is-at-charge-location` enthält `error.code: DATA_NOT_AVAILABLE`
    und meldet, dass für dieses Fahrzeug keine entsprechenden Daten vorliegen.
    Eine genauere Ursache ist nicht angegeben. Die übrigen 14 Fahrzeugendpunkte
    und die Fahrzeugliste antworteten mit HTTP 200. Vollständige redigierte
    Antworten nur lokal in temporärer Datei; keine echten Fahrzeugdaten im
    Repository. `./run_tests.sh`: Ruff und 368 Tests erfolgreich, Exit-Code 0.
    Die fachliche Unterscheidung im regulären Fehlerpfad bleibt offen.
- [ ] Battery-SoC als besondere fachliche Ableitung für Validierung, openWB und Kompatibilitäts-Mapping beibehalten, obwohl Transport und dynamische MQTT-Ausgabe generisch werden.
- [ ] Unit-Tests mit veränderten synthetischen OpenAPI-Dateien ergänzen: neuer kompatibler GET-Endpunkt ohne Codeänderung, ungültige beziehungsweise gefährliche Pfade, Scope-Aggregation über den vollständigen Katalog und isolierte Teilfehler.
- [ ] Einen lokalen und anschließend containerisierten Live-QS-Lauf über den generischen Katalog durchführen; aufgerufene Endpunktnamen und Ergebnisse dokumentieren, aber keine VIN, Position, Tokens oder vollständigen Fahrzeugdaten speichern.

**Abnahme:** Ein kompatibler neuer lesender Fahrzeugendpunkt wird allein durch
Austausch der validierten OpenAPI-Datei in Scope-Anforderung, Abrufschleife und
dynamischen MQTT-Baum aufgenommen. Fehler eines Endpunkts beeinträchtigen die
übrigen Abrufe nicht. Änderungen an Authentifizierung, HTTP-Methode,
Sicherheitsgrenzen oder inkompatiblen Antwortverträgen bleiben bewusste
Codeänderungen.

## M6 – MQTT- und openWB-Ausgabe migrieren

**Priorität:** Hoch  
**Abhängigkeiten:** M3, M5B

### M6.1 – Dynamische Topics und Mapping-Vertrag

- [x] Erfolgreiche Data-Portal-JSON-Antworten rekursiv in MQTT-Topics auflösen; Objektpfade bilden dabei automatisch die Topic-Struktur.
- [x] Neue oder bislang unbekannte Telemetriefelder ohne Codeänderung automatisch publizieren.
- [x] Topic-Segmente aus JSON-Schlüsseln deterministisch und MQTT-sicher normalisieren.
- [x] Skalare JSON-Werte retained mit QoS 1 publizieren; Objekte und Arrays rekursiv behandeln.
- [x] Eine optionale lokale CSV-Mapping-Datei für zusätzliche Topics unter `/local-files/mqtt_topic_mapping.csv` einführen und über `local-files` in den Container einbinden; JSON ist als Mapping-Format ausdrücklich ausgeschlossen.
- [x] Das CSV-Mapping ordnet über die Spalten `source_path,target_topic` einen JSON-Quellpfad einer Liste aus einem oder mehreren Ziel-Topics zu; mehrere Ziele werden als mehrere Zeilen mit identischem `source_path` eingetragen.
- [x] Relative Mapping-Ziele unterhalb von `MQTT_BASE_TOPIC` und ausdrücklich absolute Ziel-Topics unterstützen.
- [x] Werte direkt aus dem ursprünglichen API-JSON über `source_path` in Punktnotation lesen und auf den zusätzlichen MQTT-Zielen publizieren; beispielsweise `carTelematics.battery.soc → absolute:openWB/LP1/SoC` bei entsprechend aufgebautem JSON. Keine MQTT-Topics als Quelle verwenden. Die dynamische Ausgabe darf weder ersetzt noch unterdrückt werden; für die tatsächliche Battery-Antwort lautet der SoC-Quellpfad `data.batteryChargeLevelPercentage`.
- [x] Fehlende Mapping-Datei als gültige Standardkonfiguration behandeln; ungültige Einträge mit verständlichen, redigierten Meldungen ablehnen.
- [x] Den dynamischen Wurzelpfad und die Behandlung von `data`, `meta` sowie identifizierenden Feldern wie VIN ausdrücklich dokumentieren; daraus die Veröffentlichung unbekannter Telemetriefelder ohne feste Feldliste ableiten.
- [x] Die festgelegte Punktnotation für JSON-Quellpfade um eindeutige Regeln für Escaping und Array-Indizes vervollständigen und mit CSV-Beispielen dokumentieren; absolute MQTT-Ziele sind bereits durch `absolute:` gekennzeichnet.
- [x] Alle Ziele vor dem Publizieren auf MQTT-Gültigkeit und Kollisionen prüfen; unterschiedliche Quellen für dasselbe Ziel sowie Kollisionen mit dynamischen Topics ablehnen, identische Zuordnungen deduplizieren.
- [x] Eine versionierte, ausschließlich optional zu aktivierende CSV-Mapping-Beispieldatei für die wichtigsten tatsächlich verfügbaren Battery-Werte bereitstellen. Gemäß Nutzeranpassung relative Testziele unter `mappingtest/` und eine zusätzliche SoC-Ausgabe auf `absolute:polestar2-test-DataPortalAPI_absolute/SoC` zeigen; keine Legacy-Topic-Vorgabe.
- [x] In der Beispiel-Dokumentation erklären, dass fehlende Legacy-Felder nicht nachgebildet werden und Anwender die Zuordnungen für ihre Verbraucher prüfen müssen. Ohne lokale Mapping-Datei ausschließlich dynamische Telemetrie-Topics ausgeben.
- [x] Eine Entscheidungstabelle für Transportfehler, ungültige Antworten, gültige Teilantworten, fehlende Felder, explizites `null` und alte oder fehlende Quellzeitstempel festlegen. Je Fall Veröffentlichung, Beibehalten oder Löschen retained gespeicherter Werte, Statusausgabe und openWB-Verhalten definieren; HTTP 200 allein ist kein gültiger Messwert. Siehe [Datenzustände und Ausgabeentscheidungen](../doc/data-portal-data-states.md).
- [x] Payload-Regeln für Zahlen, Boolean, leere Strings und `null` dokumentieren und gegen das MVP-Konzept abstimmen; Nutzwerte klar von Zero-Length-Lösch-Payloads unterscheiden. Siehe [Payload-Vertrag](../doc/data-portal-data-states.md#payload-vertrag); die missverständliche `null`-Löschregel im MVP-Konzept ist korrigiert.

**QS-Nachweis Zielauflösung vom 17.09.2026:** Auf Basis von Commit `f29fbd9`
mit lokalen, nicht committeten Änderungen an Konfiguration, Publisher, Tests
und Dokumentation wurde `resolve_topic_mapping()` ergänzt. Relative Ziele werden
unterhalb der Basis aufgelöst; `absolute:` kennzeichnet ein Ziel ohne Basis-Präfix.
Die Regeln und Beispiele stehen in [`doc/README.md`](../doc/README.md).
`./run_tests.sh` lief mit erfolgreichem Ruff-Check, 160 bestandenen Tests und
Exit-Code 0 durch. Geprüft wurden gemischte relative/absolute CSV-Ziele,
abschließende Basis-Slashes, explizite führende Topic-Slashes, äquivalente Ziele
und leere beziehungsweise mehrdeutige Angaben. Der vom Testskript zusätzlich
gestartete Legacy-E2E-Lauf beendete einen Zyklus; er prüft nicht die neue
Mapping-Ausgabe und gab vertrauliche Debug-Daten aus, die hier nicht übernommen
werden. Die eigentliche Mapping-Veröffentlichung bleibt der nächste offene Schritt.

**Präzisierung JSON-Quelle vom 17.09.2026:** Der CSV-Parser akzeptiert jetzt
JSON-Pfade in Punktnotation. Die Zielauflösung erhält diese Quellpfade unverändert;
sie löst ausschließlich die MQTT-Zielnamen auf. Das Beispiel
`carTelematics.battery.soc,absolute:openWB/LP1/SoC` ist durch einen Regressionstest
abgedeckt. Auf derselben Commit-Basis mit lokalen Änderungen an Parser, Tests und
Dokumentation lief `./run_tests.sh` mit erfolgreichem Ruff-Check, 166 bestandenen
Tests und Exit-Code 0 durch. Der zusätzliche Legacy-E2E-Lauf beendete einen Zyklus;
die direkte JSON-Wertauswertung und zusätzliche Veröffentlichung bleiben offen.

**QS-Nachweis zusätzliche JSON-Ausgabe vom 17.09.2026:** Auf Basis von Commit
`f29fbd9` mit lokalen Änderungen an Publisher, Tests und Dokumentation publiziert
`publish_json_topics()` nun zusätzlich die über JSON-Punktpfade zugeordneten
skalaren Werte. Der Test für `carTelematics.battery.soc` bestätigt die Ausgabe
auf `openWB/LP1/SoC` und einem relativen Ziel bei unveränderter dynamischer Ausgabe.
Fehlende oder nicht skalare Quellen unterdrücken keine dynamischen Topics;
Zielkonflikte werden vor dem ersten Publish abgelehnt. `./run_tests.sh` bestand
mit Ruff, 179 erfolgreichen Tests und Exit-Code 0. Der zusätzliche Legacy-E2E-Lauf
beendete einen Zyklus; er ist kein Live-Nachweis der neuen Mapping-Ausgabe.
Dateiladen, vollständige Pfad-Syntax und Integration in die Programmsteuerung
bleiben den weiteren Aufgaben vorbehalten.

**QS-Nachweis optionales Dateiladen vom 17.09.2026:** Auf Basis von Commit
`f29fbd9` mit lokalen Änderungen an Publisher, Tests und Dokumentation wurde
`load_topic_mapping()` ergänzt. Fehlende Dateien ergeben ein leeres Mapping;
vorhandene Dateien werden als UTF-8 (optional mit BOM) eingelesen, geprüft und
aufgelöst. Fehlerhafte Kopfzeilen, zusätzliche oder fehlende Spalten, ungültige
CSV-Syntax, ungültige Quell-/Zielangaben gemäß bisherigem Vertrag, Encoding- und
Lesefehler werden ohne Ausgabe von Pfad oder Dateiinhalt abgelehnt. Fehlermeldungen
für CSV-Zeilen nennen die physische Zeilennummer. Eine reine Kopfzeile ist gültig;
eine vorhandene leere Datei gilt als Konfigurationsfehler. `./run_tests.sh` bestand
nach einer selektiven Ruff-Zeilenlängenkorrektur mit Ruff, 194 erfolgreichen Tests
und Exit-Code 0. Der zusätzliche Legacy-E2E-Lauf beendete einen Zyklus; er prüft
nicht das neue Dateiladen. Vollständige MQTT-Zielvalidierung, erweiterte Pfad-Syntax
und Einbindung in die Programmsteuerung bleiben separate Aufgaben.

**Dokumentationsnachweis Topic-Baum vom 17.09.2026:** In
[`doc/README.md`](../doc/README.md#data-portal-ausgabe-dynamischer-topic-baum)
ist `<MQTT_BASE_TOPIC>/telemetry/battery` als Battery-Wurzel festgelegt. Die
vollständige validierte Antwort behält `data` und `meta`; vorhandene VIN- und
sonstige Identifikationsfelder werden als MQTT-Nutzwerte mitpubliziert, ohne
eine VIN in der Wurzel einzuführen. Neue skalare Felder werden ohne Feldliste
rekursiv ergänzt. JSON-Quellpfade des Mappings bleiben unabhängig von der
MQTT-Wurzel. Die Dokumentation wurde gegen Publisher, vorhandene Unit-Tests
und synthetische Battery-Fixture abgeglichen; `git diff --check` war erfolgreich.
Basis: `f29fbd9` mit bestehenden lokalen Änderungen. Dieser Schritt ändert nur
Dokumentation; keine erneuten Anwendungs- oder Live-Tests. Die Einbindung der
festgelegten Wurzel in die Programmsteuerung bleibt offen.

**QS-Nachweis Pfad-Syntax vom 17.09.2026:** Punktpfade unterstützen jetzt
maskierte Punkte (`\.`), Backslashes (`\\`), Slashes (`\/`) und leere Schlüssel
(`\e`). Numerische Segmente adressieren Arrays ab Index 0 und bleiben bei Objekten
wörtliche Schlüssel. Parser und Publisher verwenden dieselbe Pfad-Auswertung;
fehlerhafte Escapes werden vor dem Publizieren abgelehnt. CSV-Beispiele und
Grenzen stehen in `doc/README.md`. Auf Basis `f29fbd9` mit lokalen Änderungen an
Publisher, Tests und Dokumentation bestand `./run_tests.sh` mit Ruff, 223 Tests
und Exit-Code 0. Dieser Schritt betrifft ausschließlich die Mapping-Pfadsyntax;
es wurde kein Container-Test durchgeführt.

**QS-Nachweis Zielvalidierung vom 17.09.2026:** Alle dynamischen und konfigurierten
Mapping-Ziele werden vor dem ersten Publish auf nicht leere, gültige UTF-8-Namen,
maximal 65.535 UTF-8-Bytes und Ausschluss von NUL und Wildcards geprüft. Konflikte
zwischen unterschiedlichen Quellen oder mit dynamischen Topics werden auch bei
fehlenden Quellen und gleichen Werten abgelehnt; identische Zuordnungen werden
dedupliziert. Die vereinfachte Prüfung im Einmallauf nutzt nun denselben Validator.
Auf Basis `f29fbd9` mit lokalen Änderungen an Publisher, Einmallauf, Tests und
Dokumentation bestand `./run_tests.sh` mit Ruff, 247 Tests und Exit-Code 0.
UTF-8-Bytegrenzen, fehlerhafte dynamische Namen, Kollisionen und ausbleibende
Publishes bei Fehlern sind automatisiert abgedeckt. `git diff --check` erfolgreich.
Kein Container-Test; der Container-Namespace-Schutz bleibt separat offen.

**QS-Nachweis Beispiel-Mapping vom 17.09.2026:** Die für die Versionierung
vorgesehene Datei `local-files/mqtt_topic_mapping.csv_sample` enthält vier
JSON-Pfad-Zuordnungen für SoC, Ladestatus, Restladezeit (Minuten) und Restreichweite
(Kilometer). Die Felder sind aus der Battery-Ausgabe bekannt und entsprechen den
bisherigen gleichnamigen Battery-Feldern. Alle Ziele liegen relativ zur
konfigurierten MQTT-Basis unter `carTelematics/battery`; die Vorlage wird nicht
automatisch aktiviert. Die aktive lokale CSV ist in `.gitignore` aufgenommen.
Mit dem vorhandenen Loader und Publisher wurden alle vier Zuordnungen gegen die
synthetische Battery-Fixture mit synthetisch ergänzter Restladezeit geprüft:
zusätzliche und dynamische Payloads stimmen überein, QoS 1 und Retain bleiben
erhalten. Prüfung ohne Netzwerkzugriff mit gemocktem MQTT-Client; keine aktive
Mapping-Datei angelegt. `git diff --check` erfolgreich. Keine Python-Codeänderung,
daher kein erneuter vollständiger Test- oder Live-Lauf.

### M6.2 – Bestätigte Veröffentlichung und dauerhaftes Topic-Inventar

- [x] Die zuletzt erfolgreich publizierte Menge der verwalteten dynamischen und Mapping-Topics in einer lokalen Zustandsdatei außerhalb des Containers persistieren.
- [x] Die lokale Zustandsdatei atomar ersetzen und Datei sowie Verzeichnis vor Telemetrie-Publishes synchronisieren.
- [x] Dauerhafte Einbindung über `local-files`, Schreibrechte und Erhalt des Inventars nach Container-Neustart im Container-Abnahme-Gate prüfen.
- [x] Nach einer fachlich validierten API-Antwort die zuvor persistierten Topics mit der nach den Feldregeln der Entscheidungstabelle aktuell erzeugten Topic-Menge vergleichen; Transportfehler und abgelehnte Antworten dürfen keine Inventarbereinigung auslösen.
- [x] Nicht mehr erzeugte verwaltete Topics mit einem leeren retained Publish (Zero-Length-Payload) und QoS 1 aus dem Broker löschen.
- [x] Vor dem ersten Telemetrie-Publish einer geänderten Topic-Menge einen ausstehenden Vorgang mit bisheriger und beabsichtigter Topic-Menge dauerhaft speichern. Die neue Topic-Menge erst als abgeschlossen übernehmen, nachdem alle aktuellen Publishes und erforderlichen Lösch-Publishes erfolgreich bestätigt wurden; Wiederaufnahme nach Absturz idempotent gestalten.
- [x] Bestätigungen und deren Timeouts ausdrücklich auswerten; ein Aufruf von `publish()` allein gilt nicht als erfolgreiche Zustellung.
- [x] Das Inventar versionieren und an Broker sowie Publisher-Instanz binden. Verhalten bei Wechsel von Broker oder `MQTT_BASE_TOPIC`, fehlender oder beschädigter Zustandsdatei und parallelen Instanzen festlegen; bei unklarer Zuständigkeit keine Topics löschen.
- [x] Exklusive Zuständigkeit für dynamische und zusätzliche Mapping-Ziele dokumentieren, insbesondere für absolute Ziele außerhalb von `MQTT_BASE_TOPIC`; eine Inventaraufnahme allein begründet kein Eigentum an fremden Topics.
- [x] Ausschließlich vom Telemetrie-Publisher verwaltete dynamische und Mapping-Topics löschen; Containerstatus-, Credential- und fremde Topics niemals aus dem Inventar ableiten oder entfernen.
- [x] Bei Umsetzung der Retained-Bereinigung den endpunktbezogenen `log`-Unterbaum ausdrücklich vor Löschungen schützen und durch Regressionstests absichern; die Diagnose-Topics sind bereits aus dem aktuellen Telemetrie-Inventar ausgeschlossen.
- [x] `<base>/container` einschließlich aller Unterpfade als stabile, separat verwaltete Betriebs- und Statusschnittstelle schützen (MQTT-Filter `<base>/container/#`); diesen Bereich weder dynamisch aus API-JSON erzeugen noch in das Telemetrie-Topic-Inventar aufnehmen.
- [x] Relative und absolute Mapping-Ziele im gesamten geschützten Container-Namespace ablehnen.
- [x] Den Umgang mit alten retained GraphQL-Topics dokumentieren: Sie gehören nicht automatisch zum neuen Inventar. Eine gezielte manuelle Bereinigung erläutern; keine pauschale Löschung des bisherigen Topic-Baums vorsehen.

**2026-10-10: Container-Persistenzabnahme bestanden.** Getesteter Code: Commit
`50d86d7`, ohne lokale Codeabweichungen. Image lokal mit
`docker build -t polestar-data-portal:inventory-check .` gebaut, Exit-Code 0;
Image-ID `sha256:06334ecbafec1248292d9e487e5abecdde606da2e63d92608c30fa0e3ee31595`.
Docker Engine 29.8.2 unter Docker Desktop; Standardbenutzer UID 999.
Lokale Compose-Datei und versionierte Vorlage binden übereinstimmend
`./local-files:/local-files` ein. Die Prüfcontainer verwendeten genau diesen
Bind-Mount, ein schreibgeschütztes Root-Dateisystem, `--network none`,
`--cap-drop ALL` und `no-new-privileges`.

- 2026-10-10: Schreiben, Datei-/Verzeichnis-`fsync` und atomarer Austausch über
  `ManagedTopicInventory` als UID 999 erfolgreich. Synthetisches Inventar v3
  separat unter `local-files/.inventory-container-check/`; reguläres Inventar
  und Credentials unverändert.
- 2026-10-10: Prozess nach gespeichertem offenem Vorgang bewusst mit Exit-Code 23
  beendet. Derselbe Container per `docker start -a` neu gestartet: bisherige und
  möglicherweise zugestellte Topics erhalten, Sperre frei, Wiederaufnahme und
  Abschluss erfolgreich mit Exit-Code 0.
- 2026-10-10: Ein zusätzlicher Container hielt die Inventarsperre; ein konkurrierender
  Container wurde mit `TopicInventoryError` ohne Dateiveränderung abgewiesen.
  Ausschließlich der Sperr-Testcontainer wurde per SIGKILL beendet (Exit-Code 137).
  Ein neuer Container konnte danach sperren, den offenen Vorgang wieder aufnehmen
  und mit leerem `pending`/`intended` abschließen, Exit-Code 0.
- 2026-10-10: Derselbe Bind-Mount schreibgeschützt: Zugriff erwartungsgemäß mit
  `TopicInventoryError` abgelehnt; SHA-256 des Testinventars davor/danach identisch.

Gesamtergebnis: sechs Prüfungen bestanden. Testdateien und gestoppte Prüfcontainer
bleiben zur Nachvollziehbarkeit erhalten; das lokale Prüfverzeichnis ist ignoriert.
Temporärer Prüfablauf und maschinenlesbares Ergebnis liegen lokal unter
`/private/tmp/polestar-inventory-acceptance/`. Keine API-/MQTT-Verbindungen;
dieser Nachweis ersetzt weder den separaten Testbroker-Test noch M8-E2E.
Nur Dokumentation und Git-Ignore-Regel geändert, daher kein erneuter Unit-Testlauf;
der Code-Prüfstand bleibt Ruff und 405 erfolgreiche Tests aus dem vorigen Schritt.

**QS-Nachweis Retained-Bereinigung vom 10.10.2026:** Basis `52d721f` mit
lokalen Änderungen an Publisher, Einmallauf, Inventar, Tests und Dokumentation.
`./run_tests.sh`: Ruff erfolgreich, 405 Tests bestanden, Exit-Code 0.
Der enthaltene lokale Data-Portal-Einmallauf bestätigte 270 MQTT-Publishes;
ein Endpunkt meldete `404 DATA_NOT_AVAILABLE`, Gesamtergebnis `partial`.
Unit-Tests prüfen entfallene dynamische und absolute Mapping-Ziele, `null`,
gültige leere Antworten, abgelehnte Antworten, geschützte Namespaces, Broker- und
Publisher-Wechsel, Sperren sowie Wiederaufnahme nach simulierten Publish-,
Lösch- und Abschlussfehlern. Version 3 speichert bestätigte, möglicherweise
zugestellte und beabsichtigte Topic-Mengen; Altinventare bleiben ohne Löschrecht
erhalten. Der lokale Live-Lauf ist kein Testbroker-Nachweis für Löschungen oder
Reconnect. Container-Persistenzabnahme und separater Broker-Integrationstest
bleiben offen. Quellzeit-Rückschritte über mehrere Zyklen werden in M7 geprüft.

**QS-Nachweis lokale Persistenz vom 18.09.2026:** Nach vollständig bestätigten
Publishes speichert der Einmallauf die eindeutige, sortierte Topic-Menge mit
Formatversion in `local-files/mqtt_topic_state.json`; `MQTT_TOPIC_STATE_FILE`
überschreibt den Pfad. Die Datei enthält keine Messwerte oder Credentials.
Fehlgeschlagene oder nur teilweise bestätigte Publishes ersetzen den vorherigen
Stand nicht; Schreibfehler führen zu einem Fehlerabschluss. Tests prüfen
dynamische und Mapping-Topics, Deduplizierung, Ersetzen, fehlgeschlagene Speicherung
und Cleanup. Basis zum Abschluss: `f6fa00e` mit lokalen Dokumentations- und
Teständerungen einschließlich Umbenennung in `tests/unit/test_runonce.py`.
`./run_tests.sh`: Ruff erfolgreich, 252 Tests bestanden, Exit-Code 0.
Shell-Syntax und `git diff --check` erfolgreich. Kein Container-Test.
Container-Persistenz, Vergleich, Löschung und vollständige Absturz-Wiederaufnahme
bleiben offen; die vorbereitende Dateiersetzung schließt diese Aufgaben nicht ab.

### M6.3 – Betriebsstatus, Change Detection und openWB

- [x] Endpunktbezogene Diagnose im Data-Portal-Einmallauf gemäß [Konzept](MVP-offizielle-Data-Portal-API.md#endpunktbezogene-log-topics) umsetzen (Nutzervorgabe 2026-10-10): unter jeder Endpunktwurzel `log/state` und `log/timestamp` retained mit QoS 1 publizieren. Bei fachlichem Erfolg `OK`, bei NoData den redigierten Konsolentext, bei anderen Fehlern den redigierten Fehler-JSON-Body als einzelne Payload ausgeben; ohne JSON-Body ein ausdrücklich lokal erzeugtes Fehlerobjekt verwenden. Ergebniszeitpunkt als ISO-8601 in UTC setzen; bei übersprungenen NoData-Endpunkten unverändert lassen.
- [x] Den endpunktbezogenen `log`-Unterbaum vor dynamischer Telemetrie und Mapping-Kollisionen schützen sowie aus dem Telemetrie-Inventar ausschließen. Tests für Erfolg, NoData, JSON-Fehlerbody, Fehler ohne JSON-Body, Redigierung, ISO-Zeitstempel und Fehlererholung ergänzen.
  - 2026-10-10: Diagnoseausgabe im Data-Portal-Einmallauf umgesetzt: `log/state`
    und `log/timestamp` für jeden tatsächlich abgerufenen Katalogendpunkt,
    bestätigt mit QoS 1 und Retain. API-Client stellt redigierte Fehlerbodies
    und Ergebniszeitpunkte bereit; übersprungene NoData-Endpunkte erhalten
    keinen neuen Zeitstempel. Lokale Validierungs-/Transportfehler werden als
    lokale JSON-Fehler markiert. Diagnosebäume sind gegen dynamische Ausgabe
    und Mapping-Ziele geschützt und werden nicht ins Telemetrie-Inventar
    aufgenommen. Auch ohne Nutzdaten erfolgt Diagnoseausgabe bei Exit-Code 1.
    Basis `b6896ba` mit lokalen Code-, Test- und Dokumentationsänderungen:
    `./run_tests.sh` mit Ruff, 400 bestandenen Tests und Legacy-Einmallauf,
    Exit-Code 0. `./run_local.sh runonce-DataPortalAPI`: 273 Publishes bestätigt
    (243 Telemetrie-/Mapping- und 30 Diagnose-Topics), ein Endpunkt mit
    `404 DATA_NOT_AVAILABLE`, Exit-Code 0. Kein Container-Test.
    Einbindung in den dauerhaften Polling-Ablauf und Schutz in der noch
    ausstehenden Retained-Bereinigung bleiben offen; daher bleiben die
    übergreifenden Aufgaben noch unvollständig.
  - 2026-10-10: Aufgabenstatus abgeglichen: Die oben nachgewiesene Diagnose im
    Einmallauf und ihre vorhandenen Schutzmechanismen sind abgeschlossen.
    Die verbleibende Integration wird separat unter M6.2 und M7 geführt;
    der vorstehende QS-Nachweis bleibt als historischer Stand erhalten.
- [x] Bestehendes LWT unter `<base>/container/connected` beibehalten.
- [x] `<base>/container/last_update` als Zeitpunkt des letzten fachlich erfolgreichen Battery-Abrufs definieren und nur dann aktualisieren. Abrufzeit, Quellzeit und MQTT-Zustellstatus unterscheiden; ein alter Quellzeitstempel darf nicht als neue Messung dargestellt werden.
- [x] Redigierten Fehlerstatus unter `<base>/container/last_error` bereitstellen.
- [x] Bestehendes `<base>/container/last_exception` beibehalten und ausschließlich redigierte technische Fehlerinformationen publizieren.
- [ ] Den Quellzeitstempel über die dynamischen Topics zugänglich machen; eine gegebenenfalls zusätzlich aufbereitete Darstellung samt Format und Mapping-Quellpfad ausdrücklich definieren, ohne einen festen Legacy-Telemetrie-Topic vorauszusetzen.
- [x] Credential-Status im Einmallauf retained publizieren:
  - [x] `<base>/container/credentials/client_secret_expires_at`
  - [x] `<base>/container/credentials/client_secret_days_remaining`
  - [x] `<base>/container/credentials/client_secret_status`
- [ ] Change Detection für SoC beibehalten.
- [ ] Nach MQTT-Reconnect aktuelle Telemetrie- und Betriebswerte erneut publizieren, auch bei unverändertem SoC; insbesondere einen Broker-Neustart ohne retained Bestand berücksichtigen.
- [x] Credential-Warnungen ab 14 verbleibenden Tagen auch im Fehlerstatus des Einmallaufs berücksichtigen. Priorität für Publikations-, API- und Credential-Fehler festlegen; ein erfolgreicher Battery-Abruf löscht aktive Credential-Warnungen nicht.
- [ ] Fehlerpriorisierung um die separate openWB-Ausgabe erweitern und Rücksetzen aktiver Fehler über mehrere Polling-Zyklen prüfen.
- [ ] openWB nur mit vorhandenem, validiertem SoC aktualisieren.
- [ ] Die optionale openWB-Verbindung und ihre Fehlerbehandlung von der Hauptausgabe trennen; ein openWB-Ausfall darf die Telemetrie-Veröffentlichung am Hauptbroker nicht blockieren. Mapping-Ziele bezeichnen Topics, keine zusätzlichen Brokerverbindungen.

**2026-10-10: Betriebsstatus und LWT im Einmallauf abgenommen.** Basis `c48d5f8`
mit lokalen Änderungen an `runonce.py`, neuem `operational_status.py`, Unit-/
Integrationstests und Dokumentation; bereits vorhandene lokale Broker-Testergänzungen
sind enthalten. MQTT-Will vor CONNECT mit `offline`, QoS 1 und Retain gesetzt;
normaler Abschluss bestätigt `offline`. Bei fehlender Offline-Bestätigung wird
kein MQTT-DISCONNECT gesendet, damit das Broker-LWT erhalten bleibt.
Abrufzeit und Credential-Zustand sowie lokale Fehlercodes/Exception-Typen werden
getrennt vom Telemetrie-Inventar publiziert. MQTT-Phase weiterhin nach API-Abruf;
Startreihenfolge, tägliche Überwachung, automatischer Reconnect und SIGTERM im
Dauerbetrieb bleiben M7. Details: [Betriebsvertrag](../doc/operations.md#mqtt-betriebsstatus-des-einmallaufs).

`./run_tests.sh`: Ruff erfolgreich, 414 Unit-Tests bestanden, vier opt-in
Integrationstests übersprungen, Exit-Code 0. Enthaltener lokaler API-/MQTT-Lauf:
278 bestätigte Publishes, ein bekannter NoData-Endpunkt, Ergebnis `partial`.
Separater Mosquitto-2.1.2-Lauf: vier Integrationstests bestanden, darunter echtes
retained Offline-LWT nach Abbruch eines eigenen Testprozesses. Kein Container-Build,
da keine Docker-/Mount-Änderung vorliegt. Quellzeit-Rückschritte und die detaillierten
Datenfehlercodes der Entscheidungstabelle bleiben gesonderte Aufgaben.

### M6.4 – QS und Abnahme

- [x] Tests mit gemocktem MQTT-Client für rekursive dynamische Topics, neue JSON-Felder, Mapping auf mehrere Ziele, fehlende und ungültige Mapping-Dateien, persistiertes Topic-Inventar, verwaiste retained Topics, Payload, QoS und Retain ergänzen.
- [x] Regressionstests für Zielkollisionen, geschützte Unterpfade, Teilantworten, `null`, Zustellfehler und beschädigte oder nicht zuordenbare Inventare ergänzen.
- [ ] Regressionstests für Quellzeit-Rückschritte über mehrere Zyklen mit M7 ergänzen.
- [x] Abbrüche vor Telemetrie-Publishes, bei Publish-/Löschbestätigungen und vor Inventarabschluss durch Fehler-Injektion testen; nach Neustart dürfen auch bereits zugestellte neue Topics nicht aus der Bereinigung verloren gehen.
- [x] Einen getrennten Integrationstest mit lokalem Testbroker für retained Werte, bestätigte Löschungen, expliziten Subscriber-Reconnect und Wiederveröffentlichung durch einen neuen Einmallauf durchführen; Unit-Tests weiterhin ohne Netzwerkzugriff ausführen. Automatischer Publisher-Reconnect im Dauerbetrieb bleibt unter M6.3/M7 offen.

**2026-10-10: Testbroker-Abnahme des Einmallaufs bestanden.** Basis `c48d5f8`
mit lokalen Ergänzungen unter `tests/integration/` und Dokumentationsänderungen;
Anwendungscode unverändert. Mosquitto 2.1.2 wurde je Test als eigener Prozess
auf `127.0.0.1` mit dynamischem Port und deaktivierter Persistenz gestartet und
anschließend beendet. API-Antworten und Credentials ausschließlich synthetisch;
eigene temporäre Zustandsdateien, keine vorhandenen Broker verwendet.

`POLESTAR_MQTT_INTEGRATION=1 .venv/bin/python -m pytest tests/integration/test_mqtt_broker.py -v`:
drei Tests erfolgreich, Exit-Code 0. Ein frischer Subscriber bestätigt retained
Payloads und QoS 1 sowie das Verschwinden gelöschter dynamischer und absoluter
Mapping-Ziele. Explizites `null` und leere Strings bleiben Nutzwerte; geschützte
und fremde Topics bleiben erhalten. Nach Subscriber-Reconnect ist der Bestand
lesbar. Nach Broker-Neustart ist der retained Bestand zunächst leer; ein neuer
Einmallauf veröffentlicht unveränderte Werte und Diagnosen erneut, ohne das
unveränderte Inventar neu zu schreiben. NoData erhält den vorherigen Messwert;
Erholung auf eine gültige leere Antwort löscht ihn und setzt die Diagnose auf `OK`.

`./run_tests.sh`: Ruff erfolgreich, 405 Unit-Tests bestanden, drei Integrationstests
standardmäßig übersprungen. Enthaltener lokaler API-/MQTT-Einmallauf erfolgreich:
270 bestätigte Publishes, ein bekannter `404 DATA_NOT_AVAILABLE`-Endpunkt,
Ergebnis `partial`, Exit-Code 0. Kein erneuter Container-Build erforderlich.
Automatischer Publisher-Reconnect, LWT und Status-Wiederveröffentlichung im
Dauerbetrieb sind durch diese Prüfung nicht abgenommen.

**Abnahme:** Die MQTT-Ausgabe bildet die gelieferte JSON-Struktur ohne fest codierte
Telemetriefeldliste dynamisch ab. Ohne Mapping-Datei entstehen keine zusätzlichen
Legacy-Telemetrie-Topics. Das optionale Beispiel-Mapping erleichtert die gezielte
Umstellung vorhandener Verbraucher, ohne Rückwärtskompatibilität zu garantieren.
Lokale Mappings können denselben Quellwert in
mehrere zusätzliche Topics schreiben und damit bestehende Node-RED-, openWB-
oder andere Zielsysteme versorgen, ohne die dynamischen Standard-Topics zu
verändern. Nach Container-Neustarts werden nicht mehr erzeugte, zuvor vom
Telemetrie-Publisher verwaltete retained Topics zuverlässig aus dem Broker
entfernt, auch nach einem Absturz während einer nur teilweise bestätigten
Veröffentlichung. Fremde und nicht eindeutig zuordenbare Topics bleiben geschützt.
Die bestehende `<base>/container/#`-Schnittstelle bleibt stabil und
wird gezielt um neue Betriebsfunktionen wie den Credential-Status ergänzt.

## M6A – Lokaler Data-Portal-Einmallauf mit MQTT-Ausgabe

**Priorität:** Vorgezogener QS-Zwischenschritt auf Nutzerwunsch

**Abhängigkeiten:** M5 und bereits umgesetzte Publisher-/Mapping-Bausteine aus M6

- [x] Den bisherigen `soc-check` zu `./run_local.sh runonce-DataPortalAPI` mit Einstiegspunkt `python -m polestar_mqtt.runonce` refaktorieren; bisherige SoC-Check-Aufrufe als dokumentierte Aliase mit MQTT-Ausgabe erhalten.
- [x] Einmal authentifizieren, VIN-Berechtigung prüfen und die aktuelle Battery-Antwort einschließlich SoC und optionalem Quellzeitstempel validieren.
- [x] Die Antwort unter `<MQTT_BASE_TOPIC>/telemetry/battery` dynamisch und zusätzlich über ein optionales JSON-Pfad-Mapping publizieren; lokal die Mapping-Datei im Repository-Verzeichnis `local-files` als Default verwenden.
- [x] MQTT-Zugangsdaten aus der vorhandenen Konfiguration verwenden; Verbindungsbestätigung und QoS-1-Publish-Bestätigungen mit begrenzter Wartezeit prüfen, danach MQTT-Verbindung und Netzwerkschleife beenden.
- [x] Nur eine Zusammenfassung ohne Credentials, Token, VIN oder Messwerte ausgeben; Fehler mit Exit-Code ungleich 0 melden.
- [x] Automatisierte Tests für Erfolg, zusätzliche Mapping-Ausgabe, ungültigen SoC, Konfigurationsfehler, Broker-Ablehnung, Verbindungs-/Publish-Fehler und ausbleibende Bestätigungen ausführen.
- [x] Den Einmallauf lokal mit echten Credentials und konfiguriertem MQTT-Testtopic ausführen.

**Abnahme:** Ein lokaler Aufruf liest die aktuelle Data-Portal-Antwort und endet
mit Exit-Code 0 erst nach Bestätigung sämtlicher MQTT-Publishes. Dieser
Zwischenschritt ersetzt weder die vollständige M6-Abnahme noch M7/M8.
Container-Test ausdrücklich auf Nutzerwunsch zurückgestellt. Dauerbetrieb,
Status-/Credential-Topics, Topic-Inventar und separate openWB-Verbindung bleiben
in ihren bisherigen Aufgaben; absolute Mapping-Ziele publizieren am Hauptbroker.

**Lokaler QS-Nachweis vom 17.09.2026:** Basis `f29fbd9` mit lokalen Änderungen
an Einmallauf, SoC-Check-Alias, Startskripten, Tests und Dokumentation.
`./run_tests.sh`: Ruff erfolgreich, 203 Tests bestanden, Exit-Code 0; der darin
enthaltene zusätzliche Legacy-E2E-Lauf ist kein Data-Portal-Nachweis.
`./run_local.sh runonce-DataPortalAPI`: neuer Data-Portal-Lauf erfolgreich,
17 MQTT-Publishes unter `polestar2-test/telemetry/battery` bestätigt, Exit-Code 0.
Das Testtopic wurde aus `.env_local` geladen; der lokale Start liest keine
Compose-Datei. Ohne lokale Mapping-Datei wurden nur dynamische Topics publiziert.
Ein erster sandboxbeschränkter Versuch scheiterte am Netzwerkzugriff; der
anschließend mit freigegebenem Netzwerkzugriff wiederholte Lauf war erfolgreich.
Es wurde kein Container gebaut oder gestartet.

## M7 – Polling, Fehlerbehandlung und Shutdown überarbeiten

**Priorität:** Hoch  
**Abhängigkeiten:** M5, M6

### Vorbereiteter nächster Schritt: HTTP-Retries vor dem Dauerbetrieb absichern

2026-10-10: Auf Basis `644ead8` vorbereitet, noch nicht implementiert. Der nächste
begrenzte Umsetzungsschritt bearbeitet die beiden bereits unten erfassten M5-QS-
Ergänzungen zu `401` und `502`. Er ist eine Voraussetzung für den späteren
Dauerbetrieb; die übrigen offenen M6-/M7-Aufgaben bleiben separat bestehen.

**Befund:** `DataPortalClient._authorized_get()` verwendet `token_refreshed` sowohl
für den nächsten erzwungenen Token-Neubezug als auch als Verbrauchsmarker des
Auth-Retry. Transport-/Server-Retries setzen diesen Wert zurück. Dadurch kann die
Folge `401 → 503 → 401` einen zweiten erzwungenen Token-Neubezug auslösen.
`TRANSIENT_HTTP_STATUS_CODES` enthält derzeit `429`, `500`, `503`, aber kein `502`.

**Umsetzungsumfang:**

- Den pro fachlichem Request verbrauchten Auth-Retry getrennt von der einmaligen
  Anforderung eines neuen Tokens führen. Transport-/Serverfehler setzen das
  Auth-Retry-Budget nicht zurück; das erneuerte Token wird anschließend normal
  aus dem TokenProvider verwendet.
- `502` in den bestehenden temporären Retry-Pfad aufnehmen, einschließlich
  Backoff/Jitter und `Retry-After`. Nach erschöpftem Budget einen bestehenden,
  passenden redigierten Serverfehlertyp verwenden und testen.
- Das Request-Budget dokumentieren: ein Erstversuch, höchstens ein zusätzlicher
  Versuch nach `401` und höchstens `max_transient_retries` temporäre Wiederholungen.
  Dies ist eine Versuchszahl, noch keine Shutdown-/Gesamtlaufzeitgarantie.
- Betroffene Dateien: `src/polestar_mqtt/polestar_api.py`,
  `tests/unit/test_data_portal_client.py` und API-/Betriebsdokumentation.
  Der bestehende Einmallauf bleibt der ausführbare Startweg.

**Abnahmefälle:**

- `401 → 503 → 401` und `401 → Transportfehler → 401`: Abbruch beim zweiten `401`,
  genau ein erzwungener Token-Neubezug; kein weiterer fachlicher Request.
- `401 → 503 → 200` und `503 → 401 → 200`: Erfolg, genau ein erzwungener
  Token-Neubezug; Transportbudget und Token-Wiederverwendung bleiben korrekt.
- `502 → 200`: erfolgreicher Retry mit dem vorgesehenen Backoff;
  wiederholtes `502`: deterministischer Abbruch nach dem konfigurierten Budget.
- Bestehende Nicht-Retry-Fälle und Redigierung bleiben erhalten. Unit-Tests
  verwenden gemockte Antworten und Wartefunktionen, ohne echte Wartezeiten.
- `./run_tests.sh` einschließlich Ruff ausführen; der darin enthaltene erfolgreiche
  lokale API-/MQTT-Einmallauf genügt als Live-Abnahme. Kein zusätzlicher Container-
  Build für diese reine API-Änderung. Danach die beiden konkreten QS-Checkboxen
  schließen und den Nachweis ergänzen.

**Anschließender Schritt:** Ressourcenlebensdauer für mehrere Polling-Zyklen
vorbereiten: HTTP-Session, TokenProvider, DataPortalClient, MQTT-Verbindung,
Inventarsperre und Credential-Monitor über Zyklen erhalten. Dabei das bisher
prozessweit ausgeschlossene NoData-Verhalten ausdrücklich entscheiden, damit
übersprungene Endpunkte später kontrolliert erneut geprüft werden können.

### Offene Umsetzung und Abnahme

- [x] Startreihenfolge festlegen: Konfiguration, MQTT, Credential-Status, Token, VIN-Prüfung, Polling (2026-12-01, `service.py`).
- [x] Vorhandenen Betriebsstatus und LWT in den Dauerlauf integrieren; Credential-Prüfung mindestens täglich ausführen und Status vor API-Abrufen verfügbar machen (2026-12-01; Prüfung je Zyklus).
- [ ] (Teilweise 2026-12-01: Diagnose ist eingebunden, Mehrzyklus-Test mit NoData → `OK` fehlt.) Die vorhandene endpunktbezogene Diagnose aus dem Einmallauf in das dauerhafte Polling einbinden und über mehrere Zyklen testen; übersprungene NoData-Endpunkte behalten ihren Diagnosezeitstempel, ein späterer Erfolg setzt den Zustand auf `OK`.
- [x] Das bisherige `wait_and_die()` entfernen (mit dem Legacy-Code entfallen; 2026-12-01 bestätigt).
- [x] Temporäre API-Fehler ohne Prozessende behandeln (2026-12-01; Wiederholung im nächsten schnellen Zyklus).
- [x] Ungültige lokale Konfiguration wie in M2 beim Start ablehnen. Berechtigungs- und Credential-Fehler zur Laufzeit klar kennzeichnen und mit langsamem Retry behandeln, damit MQTT-Status beobachtbar bleibt (2026-12-01; 30 min Pause).
- [ ] Zuständigkeit und Gesamtbudget für Retries zwischen HTTP-Client, TokenProvider und Polling festlegen; Anzahl der Versuche, Backoff-Obergrenzen und Verhalten nach Erschöpfung dokumentieren, damit verschachtelte Retries keine Request-Flut erzeugen.
- [x] Ergänzende M5-QS: `502` wie im MVP-Konzept als temporären Fehler behandeln und durch Regressionstest absichern (zusätzlich `504`; 2026-12-01).
- [x] Ergänzende M5-QS: Höchstens einen durch `401` ausgelösten Token-Neubezug pro fachlichem Request auch über gemischte Folgen wie `401 → 503 → 401` sicherstellen; einen bereits verbrauchten Auth-Retry nicht durch Transport- oder Serverfehler zurücksetzen (2026-12-01).
- [x] Begrenzte Retries des Token-Endpunkts für Transportfehler und `429`/`5xx`; `400`/`401` ohne Retry (2026-12-01).
- [ ] Erholung nach ausgeschöpften Token-Retries über mehrere Polling-Zyklen testen.
- [ ] Eine enge Docker-Restart- oder Token-Request-Schleife verhindern.
- [x] SIGTERM-Verarbeitung und MQTT-Disconnect beibehalten bzw. testen (2026-12-01; Unit-Test und lokaler Lauf: Exit 0, retained `offline`).
- [x] Polling-, Backoff- und `Retry-After`-Wartezeiten unterbrechbar gestalten; laufende Requests enden nach höchstens 30 s, `stop_grace_period: 60s` dokumentiert (2026-12-01).
- [x] Systemzeitänderungen dürfen die Access-Token-Frist nicht verfälschen; monotone Zeit verwenden (TokenProvider nutzt `time.monotonic`; 2026-12-01 bestätigt).
- [ ] Quellzeit-Rückschritte gegenüber dem zuletzt akzeptierten Stand über mehrere Polling-Zyklen ablehnen; weder Telemetrie noch Inventarbereinigung für diese Antwort ausführen.
- [ ] Integrationstests für mehrere Polling-Zyklen, Token-Erneuerung und Fehlererholung ergänzen.

**Ergänzungen aus dem Abgleich mit der Data-Portal-Dokumentation (2026-12-01):**

- [x] Endpunkte über optionales `POLESTAR_MODEL` anhand `x-supported-models` filtern; Token-Scope aus gefiltertem Katalog bilden.
- [x] `403` mit `AUTHZ_VIN_UNAUTHORIZED` / `AUTHZ_VEHICLE_MARKET_NOT_ELIGIBLE` beendet den Katalogabruf nach dem ersten Treffer.
- [x] `Retry-After` oberhalb der Backoff-Obergrenze führt ohne Wartezeit zum Fehler statt zu unbegrenztem Blockieren.
- [x] (2026-12-01: Budgetprüfung beim Start mit 80 % Planungsanteil, Zähler je HTTP-Versuch, `container/api_calls_today`, Pause bis zum nächsten UTC-Tag. Offen: ob `/token` mitzählt, Reset-Zeitpunkt des Portals, Zähler über Neustarts.) Tageslimit (10.000 Calls je Client) absichern: Mindestzyklus aus der tatsächlichen Calls-Anzahl je Zyklus ableiten statt fester 10 s, Calls je Tag zählen und als Betriebsstatus publizieren, bei Erschöpfung bis zum Tageswechsel pausieren.
  - Gemessen am 2026-12-01 (gemockter Einmallauf mit gebündelter OpenAPI): 17 Calls ohne Modellfilter (1 Token, 1 `/v1/vehicles`, 15 Endpunkte), 16 mit `POLESTAR_MODEL="Polestar 2"` (14 Endpunkte), jeweils ohne Retries. Bei 270 s Zyklus ≈ 320 Zyklen/Tag ≈ 5.100–5.400 Calls; bei 16 Calls/Zyklus liegt der rechnerische Mindestzyklus bei ≈ 138 s ohne Retry-Reserve.
  - Im Dauerlauf nicht jeden Zyklus nötig: Token nur bei Ablauf (`expiresIn`), `/v1/vehicles` z. B. stündlich, NoData-Endpunkte (z. B. `is-at-charge-location`) ausgeschlossen. Klären, ob `/token` überhaupt auf das Tageslimit zählt.
- [x] (2026-12-01: `POLESTAR_CYCLE` 270 s / `POLESTAR_SLOW_CYCLE` 1800 s; geplant ≈ 2.100 Calls/Tag.) Gestaffeltes Polling: schnell veränderliche Endpunkte (`battery`, `location`, `availability`, `exterior`, `parking-climatization`) je Zyklus, langsame (`health`, `odometer`, `pre-cleaning`, alle `charging/*`-Einstellungen) z. B. alle 30–60 min. Grobe Schätzung: ≈ 1.900 statt ≈ 5.100 Calls/Tag bei 270 s; Intervalle konfigurierbar machen.
- [x] (2026-12-01: nach `POLESTAR_CYCLE` keine weiteren Endpunkte; übersprungene bleiben fällig. Ein laufender Request wird nicht abgebrochen.) Gesamtfrist je Polling-Zyklus einführen; der Worst Case aus Timeouts und Backoff darf den Zyklus nicht beliebig verlängern.
- [ ] (Teilweise 2026-12-01: NoData-Ausschlüsse gelten bis zur stündlichen Fahrzeugprüfung und werden dann erneut versucht; dauerhafte `403`/`404` ohne NoData-Meldung werden weiter je Fälligkeit abgefragt.) Endpunktausschlüsse zyklusübergreifend steuern: dauerhafte `403`/`404` nicht jeden Zyklus wiederholen, NoData-Ausschlüsse nach N Zyklen erneut prüfen.
- [x] (2026-12-01: stündlich; nach Berechtigungsfehlern beim nächsten Versuch sofort.) `/v1/vehicles`-Prüfung nicht in jedem Zyklus ausführen (z. B. stündlich), Markt-/Berechtigungsverlust trotzdem zeitnah melden.
- [ ] Verhalten des Token-Endpunkts bei nicht freigegebenen Scopes klären; ggf. Scope-Auswahl/Endpunkt-Ausschlüsse konfigurierbar machen (auch zum Abschalten von `location`).
- [ ] Credential-Fehler (`401` am Token-Endpunkt) als eigenen Status in `container/credentials/*` melden.
- [ ] Antwortvertrag schärfen: `meta` und `meta.domain` als Pflichtfelder prüfen; Veralten über `timestamp`/`metaReceivedAt`/`metaEventId` zyklusübergreifend erkennen.
- [ ] `is-at-charge-location`: laut Web-Doku nur Polestar 3, laut gebündelter OpenAPI alle Modelle. Lokaler Lauf am 2026-12-01 lieferte `404 / DATA_NOT_AVAILABLE` für das Fahrzeug – stützt die Web-Doku. Endpunkt für `Polestar 2` ausschließen (z. B. Modellliste der lokalen OpenAPI korrigieren oder Override-Liste), damit `POLESTAR_MODEL` ihn filtert.
- [ ] `charge-locations` (laut Doku und OpenAPI nur Polestar 3) erzeugte im selben Lauf keine Fehlermeldung, wurde also vermutlich mit `200` beantwortet. Mit `debug_responses` prüfen, ob der Inhalt sinnvoll ist, bevor der Modellfilter ihn für Polestar 2 dauerhaft entfernt.
- [x] (2026-12-01: im Dauerbetrieb; der Einmallauf liest weiterhin zuerst die API.) Startreihenfolge: MQTT-Verbindung vor den API-Abrufen aufbauen und prüfen. Ein lokaler Lauf am 2026-12-01 las alle Endpunkte und scheiterte erst danach an einem nicht auflösbaren Broker – jeder Lauf mit fehlerhafter MQTT-Konfiguration verbraucht so ≈ 17 Calls.
- [x] (2026-12-01: Dauerbetrieb und Einmallauf.) Verständliche Fehlermeldung bei MQTT-Verbindungsfehlern: statt `Data Portal runonce failed (gaierror)` z. B. `MQTT broker host could not be resolved` / `MQTT connection refused`, weiterhin ohne Hostnamen oder Zugangsdaten.
- [ ] Katalog vorwärtskompatibel machen: unbekannte Pfade/`$ref` in einer lokalen OpenAPI überspringen und protokollieren statt den Start abzubrechen.
- [ ] Optional: `location.altitude`/`speed` (Strings) numerisch publizieren, `utc0` bei Timer-Zeiten auswerten, `x-delegated-account-id` für Drittanbieter-Credentials unterstützen.

- [x] Container-Abnahme des Dauerbetriebs (2026-12-01): Image gebaut; Container mit `--restart unless-stopped`, `--stop-timeout 60`, separatem Testtopic `polestar2-container-test` und temporärem `/local-files` gegen echte API und lokales Mosquitto (`host.docker.internal`). Healthcheck nach 10 s `healthy`, UID 999, erster Zyklus 14 Endpunkte / 16 Calls / 286 Topics, Inventar samt `.lock` im Mount geschrieben; `docker stop` nach 0,1 s mit Exit-Code 0, kein Neustart, retained `connected = offline`. Nicht geprüft: automatischer Neustart nach Absturz und Übergang auf `unhealthy` bei veraltetem Heartbeat (nur Unit-Test).
- [ ] Mehrzyklus-Integrationstest mit echtem Testbroker (Broker-Neustart während des Dauerbetriebs, Reconnect und erneutes `online`).
- [ ] Tageszähler über Neustarts persistieren, damit eine Neustartschleife das Limit nicht unbemerkt aufbraucht.

**Abnahme:** Der Dienst läuft nach temporären HTTP- und MQTT-Problemen weiter und beendet sich bei SIGTERM sauber.

**Nachweis 2026-12-01:** Ruff und 464 Unit-Tests sowie 4 MQTT-Integrationstests erfolgreich. Lokaler Dauerbetrieb gegen die echte API und lokales Mosquitto: erster Zyklus 15 Endpunkte, 17 Calls, 295 Topics, 1 NoData-Endpunkt; SIGTERM beendet sofort mit Exit-Code 0 und retained `connected = offline`. Mehrere echte Zyklen und Reconnect gegen den echten Broker wurden noch nicht beobachtet.

## M8 – Container, Deployment und Dokumentation migrieren

**Priorität:** Hoch  
**Abhängigkeiten:** M2–M7

- [ ] `docker-compose_example.yml` auf die neuen Variablen und sichere Platzhalter umstellen.
- [ ] `POLESTAR_EMAIL` und `POLESTAR_PASSWORD` aus der Deployment-Vorlage entfernen.
- [ ] Den ausführbaren Einstiegspunkt der neuen Programmsteuerung fertigstellen und Docker-`CMD`, den normalen lokalen Start sowie `runonce` darauf umstellen; keine Legacy-Credentials mehr in diesen Startwegen voraussetzen.
- [ ] `README.md` mit Credential-Erstellung, Secret-Ablaufdatum, Migration und MQTT-Vertrag aktualisieren.
- [ ] Das MVP-Konzept mit der hier festgelegten dynamischen Topic-Ausgabe und dem optionalen Beispiel-Mapping synchronisieren; bereits geklärte API-Fragen auf die M0-Nachweise verweisen lassen.
- [ ] Schreibrechte des Containerbenutzers auf dem dauerhaft eingebundenen Zustandsverzeichnis sowie Verhalten bei Schreibfehlern prüfen und dokumentieren.
- [ ] `Synology-howto.md` aktualisieren.
- [ ] Lokale, ignorierte `docker-compose.yml` für den E2E-Test anpassen.
- [ ] Docker-Image lokal bauen und automatisierte Tests darin ausführen.
- [ ] Multi-Arch-Build im Workflow `.github/workflows/docker-publish.yml` verifizieren.
- [ ] End-to-End-Test mit echten Credentials, MQTT und optional openWB zuerst über den normalen lokalen Start und danach über den regulären Container-Start durchführen; keinen Auth-/SoC-Sondereinstieg als Ersatz verwenden. `runonce` separat prüfen.
- [ ] Im E2E-Test sowohl Betrieb ohne Mapping als auch die ausdrücklich aktivierte Beispiel-Zuordnung prüfen; dynamische Topics müssen in beiden Fällen erhalten bleiben.
- [ ] Vor einem Produktionsrelease die Endpunkt-Klassifizierung aus M0 erneut prüfen und dokumentieren. Ein erfolgreicher Sandbox-Test allein ist kein Nachweis einer Produktionsfreigabe; einen weiter bestehenden Sandbox-Vorbehalt in den Release-Hinweisen ausweisen.
- [ ] In Logs und MQTT prüfen, dass weder Client Secret noch Access Token vorkommen.
- [ ] Neue QS-Nachweise mit Zeitpunkt, Szenario, Ergebnis und Commit beziehungsweise Image-Digest versehen; lokale Abweichungen vom Commit benennen, vertrauliche Daten weiterhin auslassen.

**Abnahme:** Das neue Image startet anhand der versionierten Beispielkonfiguration; Login, VIN-Prüfung, SoC-MQTT-Publikation und Ablaufwarnung funktionieren im E2E-Test.

## M8A – Security Hardening und Release-Gate

**Priorität:** Hoch
**Abhängigkeiten:** erfolgreicher M8-End-to-End-Test

Dieser Meilenstein trennt den einmaligen Sicherheitsreview des neuen Codes von
wiederholbaren Prüfungen, die zukünftig jeden Pull Request und regelmäßige
Wartungszyklen absichern. Die automatisierten Prüfungen laufen ohne echte
Polestar-, MQTT- oder openWB-Credentials; der lokale E2E-Test bleibt ein
separater, bewusst freigegebener Betriebsnachweis.

- [ ] Einen dokumentierten manuellen Security-Code-Review für `src/polestar_mqtt/`, Dockerfile, Compose-Dateien und GitHub-Workflows durchführen. Prüfen: keine Shell-/`eval`-/`exec`-Aufrufe, keine unsicheren Deserialisierer, keine unkontrollierten Dateipfade, keine unredigierten Exceptions sowie korrekte Fehler- und Berechtigungsgrenzen.
- [ ] Einen kurzen Threat-Model-Nachweis erstellen: Credentials und Tokens, VIN und Location, lokale OpenAPI-/CSV-Dateien, MQTT-Broker, Container-Zustandsdateien, GitHub Actions und Container-Registry als Schutzgüter beziehungsweise Angriffsflächen erfassen.
- [ ] Negativtests für manipulierte OpenAPI-Dateien, CSV-Mappings, MQTT-Topic-Namen, Dateipfade und Redaction ergänzen; insbesondere SSRF über `servers`, Schreiboperationen, Wildcards, NUL, Pfad-Traversal und vertrauliche Werte in Fehlermeldungen abdecken.
- [ ] Ein deterministisches `security_tests.sh` für die lokale und CI-Ausführung einführen. Es führt mindestens Ruff, die Unit-Tests und die statische Python-Sicherheitsanalyse mit Bandit aus und benötigt keine echten Laufzeit-Credentials.
- [ ] `pip-audit` gegen Runtime- und Development-Requirements ergänzen; bekannte Findings mit Begründung zeitlich begrenzt dokumentieren, neue nicht akzeptierte CVEs lassen den Check fehlschlagen.
- [ ] Einen Container-/Filesystem-Scan des gebauten Images, beispielsweise mit Trivy, ergänzen und den Umgang mit Findings sowie das Basisimage-Update dokumentieren.
- [ ] Einen Secret-Scan des Arbeitsbaums und der Git-Historie, beispielsweise mit Gitleaks, durchführen; echte Fundstellen rotieren oder aus der Historie nach einem abgestimmten Incident-Verfahren entfernen.
- [ ] GitHub Code Scanning mit CodeQL für Python und GitHub-Actions aktivieren; auf Pull Requests, Pushes nach `main` und zeitgesteuert mindestens wöchentlich ausführen. Die Verfügbarkeit hängt bei privaten Repositories von GitHub Code Security ab.
- [ ] Die GitHub Dependency-Review-Action für Pull Requests aktivieren und neue verwundbare Runtime- oder Development-Dependencies nach einer festgelegten Schweregrenze blockieren.
- [ ] Dependabot für `pip`, Docker und `github-actions` mit wöchentlichem Rhythmus einrichten. Update-PRs zunächst nicht automatisch mergen; sie durchlaufen die regulären Tests und Security-Gates.
- [ ] Bestehende GitHub-Actions auf vollständige, geprüfte Commit-SHAs pinnen und pro Workflow beziehungsweise Job minimale `permissions` festlegen. Build ohne Push von Publish-Jobs mit Registry-Secrets trennen.
- [ ] Branch Protection so konfigurieren, dass Tests, Lint, Security-Checks und Dependency Review vor dem Merge nach `main` erforderlich sind.
- [ ] Den einmaligen Security-Review, Toolversionen, Findings, akzeptierte Restrisiken und das konkrete Scan-Ergebnis ohne vertrauliche Daten dokumentieren.

**Abnahme:** Der neue Code, das Image und die CI-Konfiguration sind manuell
reviewt. Wiederholbare lokale und GitHub-Prüfungen erkennen Code-, Dependency-,
Secret-, Container- und Workflow-Risiken frühzeitig. Nicht akzeptierte Findings
blockieren einen Merge oder Release; Ausnahmen sind nachvollziehbar und zeitlich
begrenzt dokumentiert.

## M9 – Alten API-Code entfernen und Migration abschließen

**Priorität:** Hoch  
**Abhängigkeiten:** erfolgreicher M8A-Security- und Release-Gate für den Release-Abschluss.

2026-10-10: Auf ausdrücklichen Nutzerauftrag wurde die Legacy-Entfernung vorgezogen.
Lokaler Standardstart, `runonce` und Docker verwenden vorerst den vorhandenen
Data-Portal-Einmallauf; die Compose-Vorlage deaktiviert automatische Neustarts.
M7 sowie die vollständigen M8/M8A-Release-Gates bleiben offen. Die SoC-Aliase
bleiben für bestehende Entwicklungsbefehle unterstützt. Historische QS-Nachweise
beschreiben weiterhin den damaligen Stand.

QS 2026-10-10 (Arbeitsbaum mit lokalen, noch nicht committeten Änderungen):
`./run_tests.sh` ohne Logumleitung ausgeführt: Ruff erfolgreich, 375 Tests bestanden,
anschließender Data-Portal-Einmallauf mit Exit-Code 0 und 273 bestätigten MQTT-Topics.
Ein Endpunkt meldete `DATA_NOT_AVAILABLE`; der Einmallauf meldete entsprechend
`partial`. Dauerbetrieb, LWT und separate OpenWB-Ausgabe wurden nicht geprüft.
Docker-Build erfolgreich: lokales Image `polestar-data-portal:legacy-removal`,
Image-ID `sha256:6ab3434668b2825fc3b0587018998a25ac663ef3a8ab0b3e746d301b34ad8d3b`.
Netzwerkfreier Container-Smoke-Test bestätigt Imports, OpenAPI-Katalog und die
Abwesenheit der entfernten Module sowie lokaler Python-Caches. Ein Container-E2E-Lauf
mit echten Credentials ist damit nicht nachgewiesen.



- [x] Polestar-ID-, PKCE- und Benutzer-Login-Code entfernen.
- [x] Refresh-Token-Code entfernen.
- [x] GraphQL-Requests an `mystar-v2` entfernen.
- [x] Nicht mehr benötigte Imports und Abhängigkeiten entfernen.
- [ ] Verbliebene Übergangsnamen und Einstiegspunkte bereinigen: `soc-check`, `run_soc_check.sh` und `polestar_mqtt.soc_check` bei der finalen Umschaltung entfernen oder ihre weitere Unterstützung ausdrücklich begründen; Referenzen und Laufzeitbeschreibungen in README, `doc/`, `AGENTS.md` und `TASKS.md` aktualisieren. Historische QS-Nachweise unverändert lassen. Die aktuellen Einmallauf-Tests heißen bereits `tests/unit/test_runonce.py` und testen direkt `polestar_mqtt.runonce`.
- [ ] Veraltete Umgebungsvariablen aus allen Dokumenten entfernen.
- [ ] Optional beim Start eine eindeutige Fehlermeldung für noch gesetzte Altvariablen ausgeben.
- [ ] Gesamte Testsuite, Linter und Docker-Build ausführen.
- [ ] Den E2E-Test nach Entfernung des Legacy-Codes mit dem finalen Image über dessen regulären Startweg wiederholen und den getesteten Image-Digest dokumentieren.
- [ ] Release Notes mit Breaking Changes und Migrationsanleitung erstellen.

**Abnahme:** Zur Laufzeit existiert keine Abhängigkeit mehr von der inoffiziellen API; Tests, Image-Build und E2E-Test sind erfolgreich.

## M10 – Optionale Home-Assistant-Autokonfiguration

**Priorität:** Optionale Erweiterung auf Nutzerwunsch

**Abhängigkeiten:** M6–M9, insbesondere stabiler Topic-Vertrag und MQTT-Verfügbarkeit

Ziel: Ausgewählte MQTT-Messwerte per Discovery bekannt machen, sodass Home
Assistant ein Fahrzeuggerät mit den zugehörigen Entitäten automatisch anlegt.
Voraussetzung ist eine eingerichtete HA-MQTT-Integration am verwendeten Broker.
Grundlagen: [MQTT Discovery](https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery)
und [MQTT Sensor](https://www.home-assistant.io/integrations/sensor.mqtt/).

- [ ] HA-Discovery ausdrücklich optional und standardmäßig deaktiviert konfigurieren; Discovery-Präfix (standardmäßig `homeassistant`) einstellbar machen.
- [ ] Eine explizite Auswahl zu veröffentlichender JSON-Pfade und ihrer HA-Metadaten vorsehen, zunächst etwa SoC, Ladestatus, Restladezeit und Reichweite. Unbekannte dynamische MQTT-Felder nicht automatisch als HA-Entitäten anlegen.
- [ ] Entitäten über gemeinsame `device.identifiers` einem Fahrzeuggerät zuordnen; Gerätekennung aus der VIN ableiten und synthetische Kennungen in Tests und Beispielen verwenden.
- [ ] Stabile Entity-`unique_id` nach dem Schema `<VIN>-<JSON.Pfad.mit.Punkt>` vorsehen, beispielsweise `<VIN>-data.batteryChargeLevelPercentage`. Kanonische Pfaddarstellung und kollisionsfreie Kodierung für besondere Schlüssel/Array-Indizes festlegen; IDs unabhängig von Anzeigenamen und MQTT-Basis halten.
- [ ] `unique_id`, Discovery-Topic-Kennung und HA-`entity_id` unterscheiden: Die Discovery-Topic-Kennung regelkonform kodieren; die sichtbare `entity_id` wird von HA verwaltet und muss nicht der `unique_id` entsprechen.
- [ ] Test- und Produktionsinstanzen desselben Fahrzeugs getrennt betreibbar machen: optionalen Instanz-Namespace für Discovery- und Geräte-/Entity-IDs vorsehen. Ein anderes MQTT-Testtopic allein verhindert keine HA-ID-Kollisionen.
- [ ] Discovery-Konfigurationen mit `state_topic`, Anzeigename, passendem Entity-Typ, Einheit sowie fachlich passenden `device_class`/`state_class` erzeugen; keine Messklasse pauschal für alle Felder setzen.
- [ ] Für Werte wie Ladestatus eine explizite Wertetabelle beziehungsweise ein HA-`value_template` vorsehen, beispielsweise `CHARGING_STATUS_V2_IDLE` → `idle`. Verhalten für neue/unbekannte Statuscodes und `null` definieren; Enum-Optionen bei Bedarf konsistent halten. Diese Werteübersetzung von der vorhandenen JSON-Pfad-zu-Topic-Zuordnung trennen und die dynamischen Rohwerte unverändert lassen.
- [ ] Discovery-Konfigurationen retained veröffentlichen und nach HA-Neustart/Birth sowie MQTT-Reconnect wieder verfügbar machen; Availability an den vorgesehenen Betriebsstatus anbinden und von Messwertalter unterscheiden.
- [ ] Eigene Discovery-Topics separat inventarisieren; abgewählte Entitäten und deaktivierte Discovery gezielt abmelden, ohne fremde Discovery-Konfigurationen oder Telemetrie-Topics zu löschen. Vorübergehend fehlende Messwerte dürfen Geräte nicht ständig entfernen und neu anlegen.
- [ ] Tests für stabile IDs, Gerätezuordnung, Auswahl, Statusübersetzung, unbekannte Werte, Neustarts und Abmeldung ergänzen. Anschließend E2E-Test mit einer HA-Testinstanz durchführen.
- [ ] Konfiguration und Migration dokumentieren, einschließlich Sichtbarkeit der VIN-basierten IDs in MQTT/HA und Trennung von Test-/Produktionsinstanzen; keine echten VINs in Logs oder versionierte Beispiele aufnehmen.

**Abnahme:** Bei aktivierter Discovery erscheint pro Fahrzeug und Instanz ein
Gerät mit ausschließlich den ausgewählten Entitäten. Zustände und Statusübersetzungen
stimmen mit der Quelle überein; Neustarts erzeugen keine Duplikate. Bei deaktivierter
Discovery entstehen keine neuen HA-Ankündigungen, und die normale MQTT-Ausgabe
funktioniert unabhängig davon weiter. Die Umsetzung dieses Meilensteins ist offen.

## Nicht Teil dieses MVP

- Charging-Schreiboperationen
- Delegation über `x-delegated-account-id`
- automatische Erstellung oder Rotation des Client Secrets
- automatischer Download oder ungeprüfte Aktivierung einer OpenAPI-Datei zur Laufzeit
- automatische Unterstützung inkompatibler Änderungen an Authentifizierung, HTTP-Methoden oder Antwortverträgen allein durch Austausch der OpenAPI-Datei
- persistente Speicherung bereits ausgegebener Ablaufwarnungen
- automatische Auswahl einer VIN bei mehreren Fahrzeugen
- garantierte Rückwärtskompatibilität zu Legacy-Telemetrie-Topics oder automatische Aktivierung des Beispiel-Mappings
