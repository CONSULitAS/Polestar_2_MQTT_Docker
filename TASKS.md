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

## Priorität kritisch (Security)

Stand 2026-12-10: kompletter Scan von `src/`, Tests-Skripten, `Dockerfile`,
`docker-compose_example.yml` und CI-Workflows. `pip-audit` gegen die aktuell
installierten Versionen meldet keine bekannten CVEs; die Git-Historie enthält
keine echten Zugangsdaten (nur Platzhalter aus Doku/`.env.example`).

### Kritisch

- [x] S1 Token- und Session-Logging entschärfen
  - Kontext: `src/auth.py` schrieb vollständige Refresh-Tokens, Access-Token-Präfixe,
    Session-Cookies, `code_verifier` und `path_token` ins Log.
  - Ziel: keine Secrets in Logs (AGENTS.md), nur gekürzte/maskierte Ausgabe.
  - Akzeptanz: Logs enthalten keine vollständigen Tokens/Cookies mehr; Login/Refresh unverändert.
  - Erledigt 2026-12-10: `_mask_secret()` loggt Länge und SHA-256-Fingerabdruck
    (`access_token = <1028 chars, sha256:26e1a4a0>`), damit Rotation sichtbar bleibt.
    Tests decken Token-, Refresh- und Session-Material ab.

- [ ] S2 MQTT-Kommunikation absichern (TLS)
  - Kontext: `src/Polestar_2_MQTT.py` verbindet Broker und OpenWB nur per Klartext
    auf Port 1883; `username_pw_set()` überträgt Zugangsdaten unverschlüsselt.
  - Ziel: optionales TLS (`MQTT_TLS`, CA-Pfad, Zertifikatsprüfung) für Broker und OpenWB.
  - Akzeptanz: TLS-Betrieb per ENV aktivierbar, Klartext bleibt rückwärtskompatibel,
    Doku (`README`, `doc/operations.md`) aktualisiert.

### Hoch

- [ ] S3 Zugangsdaten nicht über Container-Umgebungsvariablen führen
  - Kontext: `docker-compose_example.yml` reicht `POLESTAR_PASSWORD`, `MQTT_PASSWORD`
    als ENV durch (sichtbar per `docker inspect`, in Prozess-Env und Crash-Dumps);
    `.env`/`.env_local` liegen lokal mit Modus 0644.
  - Ziel: Secrets per Datei-Mount/Docker Secret beziehen, `.env` nur mit 0600.
  - Akzeptanz: Passwörter erscheinen nicht mehr in `docker inspect`; Startpfad dokumentiert.

- [ ] S4 OAuth-State zufällig erzeugen
  - Kontext: `get_login_flow()` und `get_path_token()` verwenden den festen
    State `ea5aa2860f894a9287a4819dd5ada85c`; CSRF-Schutz ist damit wirkungslos.
  - Ziel: State pro Login zufällig (`os.urandom`) erzeugen und im Callback prüfen.
  - Akzeptanz: State ist pro Versuch eindeutig; bestehende State-Prüfung greift unverändert.

- [ ] S5 Timeouts für alle HTTP-Requests setzen
  - Kontext: alle `requests.get/post` in `src/auth.py` und `src/Polestar_2_MQTT.py`
    laufen ohne `timeout`; ein hängender Endpunkt blockiert den Zyklus unbegrenzt.
  - Ziel: Connect-/Read-Timeout (z. B. 10 s/30 s) zentral konfigurieren.
  - Akzeptanz: kein Request ohne Timeout; Timeout-Fehler landen im bestehenden Fehlerpfad.

- [ ] S6 Diagnose-Topics datensparsam halten
  - Kontext: `publish_error_and_raise()` publiziert Meldung und Exception-Text retained
    auf `container/last_error`/`last_exception`; zusätzlich werden komplette
    API-Antworten inkl. VIN retained unter `MQTT_BASE_TOPIC` verteilt.
  - Ziel: Fehlertexte ohne sensible Anteile, VIN-/Fahrzeugdaten nur wo nötig.
  - Akzeptanz: Diagnose-Topics enthalten keine Tokens/Response-Bodies; Topic-Layout bleibt kompatibel.

### Mittel

- [ ] S7 Redirect-Ziel exakt validieren
  - Kontext: `_follow_redirects()` prüft den Callback per
    `next_url.startswith(self.redirect_uri)`; `…/sign-in-callback@fremdhost` würde passen.
  - Ziel: Vergleich über Schema + Host + Pfad (`urllib.parse`), keine Präfix-Prüfung.
  - Akzeptanz: manipulierte Redirect-Ziele führen zu `AuthError`; Testfall vorhanden.

- [ ] S8 Code-Laden aus dem Mount `/local-files` absichern
  - Kontext: `/local-files/graphql_queries.py` wird als Python-Modul importiert; das
    Volume ist im Compose-Beispiel beschreibbar gemountet (RCE-Vektor bei Manipulation).
  - Ziel: Mount `:ro`, Laden nur aus vertrauenswürdigem Pfad, Fehlerfall klar loggen.
  - Akzeptanz: Compose-Beispiel nutzt Read-only-Mount; Doku weist auf das Risiko hin.

- [ ] S9 Build-Supply-Chain härten
  - Kontext: `Dockerfile` nutzt `python:3-slim` ohne Digest und `apt upgrade`;
    `src/requirements.txt` ist ungepinnt. Ursprünglich fehlten außerdem Dependabot
    für `pip` und `pip-audit` in der CI.
  - Erledigt 2026-12-10: Dependabot für `pip` (`/src` und `/`) sowie `pip-audit`
    in `python-tests.yml` (W2). Offen: Base-Image per Digest, gepinnte Versionen
    in `src/requirements.txt`, `pip-audit` in `run_tests.sh`.
  - Ziel: reproduzierbarer Build, gepinnte Abhängigkeiten, automatisierte CVE-Prüfung.
  - Akzeptanz: Base-Image per Digest, `requirements.txt` mit Versionen,
    `pip-audit` als CI-Schritt **und** in `run_tests.sh`.

- [x] S10 `.dockerignore` einführen
  - Kontext: ohne `.dockerignore` wandert der komplette Repo-Kontext (inkl. `.env`,
    `.venv`, Laufzeitdaten) an Builder und CI-Cache.
  - Ziel: Build-Kontext auf `src/` und Nötiges reduzieren.
  - Akzeptanz: `.dockerignore` schließt `.env*`, `.venv`, `local-files`, `.git` aus.
  - Erledigt 2026-12-10: `.dockerignore` ergänzt (Secrets, `.venv`, Caches,
    `local-files`, `state`, Tests/Doku); der Dockerfile kopiert weiterhin nur `src/`.
    Docker-Build konnte lokal nicht gegengeprüft werden, weil der Docker-Daemon
    nicht lief.

- [ ] S11 CI-Workflows härten
  - Kontext: Actions sind per Major-Tag statt Commit-SHA gepinnt. Der ursprünglich
    genutzte `LINTER_TOKEN`-PAT ist mit W1 entfallen.
  - Erledigt 2026-12-10: Push-Trigger in `docker-publish.yml` auf `main` und
    `v*.*.*`-Tags begrenzt (Tags mit `type=ref,event=tag`), Keepalive auf
    `contents: write` reduziert (30-Tage-Schwelle),
    Docker-Hub-Credential vereinheitlicht, Cleanup-Workflow auf
    Least-Privilege und Owner-unabhängige Endpunkte umgestellt.
  - Ziel: SHA-Pinning; ungenutzte Secrets (`LINTER_TOKEN`, `TOKEN`,
    `DOCKERHUB_PASSWORD`) entfernen.
  - Akzeptanz: Workflows nutzen gepinnte SHAs und minimale `permissions`; PRs aus Branches
    erhalten keinen Zugriff auf langlebige Secrets.
  - Offen: SHA-Pinning aller `uses:`-Einträge. Dependabot aktualisiert Actions nur
    auf Tags, nicht auf SHAs – dafür ist Renovate oder manuelle Pflege nötig
    (Entscheidung in [agents/github-workflows.md](agents/github-workflows.md) festhalten).
  - Vorgehen und Erkenntnisse: siehe [agents/github-workflows.md](agents/github-workflows.md).

### Niedrig / Hygiene

- [x] S12 Laufzeitdaten aus Git heraushalten
  - Kontext: `local-files/mqtt_topic_state.json*` und `local-files/.inventory-container-check/`
    sind untracked und waren nicht in `.gitignore`; sie enthalten das Topic-Inventar (inkl. VIN-Pfade).
  - Ziel: Laufzeitdateien ignorieren, keine Fahrzeugdaten versehentlich committen.
  - Akzeptanz: `.gitignore` deckt diese Pfade ab; `git status` bleibt sauber.
  - Erledigt 2026-12-10: Regeln aus dem `DataPortalAPI`-Branch übernommen
    (`mqtt_topic_state.json`, `.lock`, `.inventory-container-check/`).

- [ ] S13 Lokale Skript-Hygiene
  - Kontext: `run_local.sh` liest `.env` per `source` (Shell-Ausführung) ein; die Dateien
    liegen mit 0644 vor.
  - Ziel: ENV-Datei ohne Shell-Auswertung parsen (nur `KEY=VALUE`), Rechte 0600 empfehlen.
  - Akzeptanz: Sonderzeichen in Passwörtern brechen den Start nicht; Doku weist auf 0600 hin.

- [ ] S14 Container-Härtung im Compose-Beispiel
  - Kontext: keine `read_only`-Rootfilesystem, keine `cap_drop`, keine Ressourcenlimits.
  - Ziel: `read_only: true` (mit `/tmp` tmpfs), `cap_drop: [ALL]`, Speicher-/CPU-Limits.
  - Akzeptanz: Container läuft mit gehärteter Konfiguration durch einen Polling-Zyklus.

- [ ] S15 Broker-Anforderungen dokumentieren
  - Kontext: `MQTT_USER`/`MQTT_PASSWORD` sind standardmäßig leer; anonyme Broker werden
    ohne Warnung akzeptiert.
  - Ziel: Betriebsempfehlung (Auth + ACL + TLS) in `doc/operations.md` ergänzen und beim
    Start ohne MQTT-Auth einen Hinweis loggen.
  - Akzeptanz: Doku enthält eine Security-Checkliste; Startwarnung bei anonymem Broker.

## Workflow-Hygiene (CI)

Offene Punkte aus der Workflow-Review (vgl. [agents/github-workflows.md](agents/github-workflows.md)).
Erledigt am 2026-12-10: Keepalive-Permissions/Schwelle, Publish-Trigger und
`BASE_IMAGE`, ein Docker-Hub-Credential, Cleanup für GHCR und Docker Hub,
Dependabot mit `pip`/Gruppen/`ignore`.

- [x] W1 `linter.yml` härten
  - Kontext: nutzte ein `LINTER_TOKEN`-PAT in einem PR-getriggerten Workflow,
    `DEFAULT_BRANCH: ${{ github.base_ref }}` zeigte auf den PR-Zielbranch statt
    auf `main`, lief nur bei PRs (main wurde nie gelintet), kein Timeout.
  - Ziel: `${{ github.token }}`, `DEFAULT_BRANCH: main`, Push-Trigger auf `main`,
    `timeout-minutes`, `workflow_dispatch` zum Testen.
  - Akzeptanz: Lint-Lauf ohne PAT erfolgreich; `LINTER_TOKEN` löschbar.
  - Erledigt 2026-12-10: Lauf 48645717835 grün. Zusätzlich nötig: `docker-publish.yml`
    hatte keine Top-Level-Permissions (Checkov CKV2_GHA_1) – jetzt `contents: read`.
    `MARKDOWN_PRETTIER`, `NATURAL_LANGUAGE` und `JSCPD` deaktiviert (formatierten
    die deutsche Doku um bzw. meldeten generiertes Node-RED-JSON).

- [x] W2 `python-tests.yml` erweitern
  - Kontext: CI prüfte nur `pytest`; `ruff.toml` und `pip-audit` wurden nur lokal
    (`run_tests.sh`) genutzt.
  - Ziel: Ruff- und pip-audit-Schritt, `timeout-minutes`, pip-Cache; optional
    Matrix 3.9/3.12 (ruff `target-version = py39`).
  - Akzeptanz: PR-Lauf zeigt Lint- und Audit-Ergebnis; Lint-Fehler machen den Job rot.
  - Erledigt 2026-12-10: Lauf 48645260025 mit Ruff („All checks passed") und
    pip-audit („No known vulnerabilities found"). Matrix weiterhin offen.

- [x] W3 `keep-github-actions-alive.yml` nachschärfen
  - Kontext: kein Timeout, keine sprechende Commit-Nachricht, kein `concurrency`.
  - Ziel: `timeout-minutes: 10`, `COMMIT_MESSAGE: "chore: keepalive"`, `concurrency`.
  - Akzeptanz: Keepalive-Commits sind in der Historie eindeutig erkennbar.
  - Erledigt 2026-12-10: Lauf 48647049808 grün („Last commit is '0' days ago →
    nothing to do"); Commit-Nachricht greift beim nächsten echten Keepalive.

- [x] W4 `docker-cleanup.yml` absichern
  - Kontext: kein `concurrency`; ein paralleler manueller Lauf berechnet dieselben
    Kandidaten und scheitert am zweiten DELETE mit 404. Ergebnisse standen nur im Log.
  - Ziel: `concurrency`-Gruppe und `$GITHUB_STEP_SUMMARY` mit Zählern.
  - Akzeptanz: Paralleler Lauf kann nicht doppelt löschen; Summary zeigt Bilanz.
  - Erledigt 2026-12-10: Lauf 48647042999 grün (212 GHCR-Versionen, 2 geschützt,
    0 gelöscht; 6 Docker-Hub-Tags), Summary enthält beide Registries.

- [x] W5 `docker-publish.yml` ergänzen
  - Kontext: kein Herkunftsnachweis, kein Build-Cache; Cosign-/`docker_meta`-Blöcke
    waren auskommentierter Ballast.
  - Ziel: `provenance: true`, `sbom: true`, `cache-from/to: type=gha`, tote
    Kommentare entfernen.
  - Akzeptanz: Build bleibt erfolgreich und wird schneller; Attestation sichtbar.
  - Erledigt 2026-12-10: Lauf 48647034973 grün; Log zeigt `--attest type=provenance`
    und `type=sbom` sowie `importing cache manifest from gha:…`.

- [x] W7 Lint-Zusammenfassung als PR-Kommentar (auch für Fork-PRs)
  - Kontext: Super-Linter schreibt seine Zusammenfassung nur auf die Run-Seite.
    Bei `pull_request`-Läufen aus Forks ist der `GITHUB_TOKEN` read-only, ein
    `pull-requests: write` im Linter-Workflow würde dort also nichts bewirken.
  - Ziel: `SAVE_SUPER_LINTER_OUTPUT` + Artefakt im Linter-Workflow, dazu ein
    Folgeworkflow auf `workflow_run`, der im Basis-Repo kommentiert und einen
    bestehenden Kommentar aktualisiert statt neue anzulegen.
  - Akzeptanz: Kommentar erscheint bei Fork-PRs (#33, künftige Beiträge);
    im Folgeworkflow wird kein PR-Code ausgecheckt oder ausgeführt.
  - Erledigt 2026-12-10: Test-PR #34 (Doku-Änderung) – Lauf 48650400024 grün,
    Artefakt `super-linter-output` (7,5 kB), Kommentar mit Linter-Tabelle auf dem
    PR (48650647956). Erneuter Lint-Lauf aktualisiert denselben Kommentar
    (ID unverändert, nur `updated_at`). PR danach geschlossen, Branch gelöscht.

- [x] W6 Repo-/Secret-Hygiene
  - Kontext: ungenutzte Secrets `LINTER_TOKEN`, `TOKEN`, `DOCKERHUB_PASSWORD`;
    kein `SECURITY.md` für das öffentliche Repo.
  - Ziel: Secrets löschen, `SECURITY.md` mit Meldeweg anlegen;
    `dependency-review-action` für PRs.
  - Akzeptanz: `gh secret list` zeigt nur noch benötigte Einträge; `SECURITY.md`
    existiert; PRs werden auf hohe Schwachstellen in neuen Abhängigkeiten geprüft.
  - Erledigt 2026-12-10: die drei Secrets sind gelöscht, es bleiben
    `DOCKERHUB_USERNAME` und `DOCKERHUB_TOKEN`. `SECURITY.md` dokumentiert den
    privaten Meldeweg; `dependency-review.yml` prüft PRs auf `high`-Findings
    (ohne PR-Kommentar, damit Fork-PRs gleich behandelt werden).

## Weitere Aufgaben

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

- [x] 2026-12-10: Doku nachgezogen – S9 und S11 als teil-erledigt präzisiert, W6 wieder geöffnet (SECURITY.md und Dependency-Review fehlten noch), Dependency-Review-Erkenntnisse in `agents/github-workflows.md` ergänzt.
- [x] 2026-12-10: W6 abgeschlossen und S10 umgesetzt – `SECURITY.md` mit privatem Meldeweg, `dependency-review.yml` (fail-on-severity `high`, kein PR-Kommentar wegen Fork-Token), `.dockerignore` reduziert den Build-Kontext; README und Workflow-Doku aktualisiert.
- [x] 2026-12-10: W1/W2/W6 (Teil) erledigt – Linter ohne PAT mit fixiertem `DEFAULT_BRANCH`, Python-CI mit Ruff und pip-audit, ungenutzte Secrets entfernt. Linter lief zuvor dauerhaft rot (Checkov-Befund, Markdown-Prettier, Natural Language, JSCPD).
- [x] 2026-12-10: S1 umgesetzt – Tokens, Cookies, `code_verifier` und `path_token` werden nur noch als Längen-/SHA-256-Fingerabdruck geloggt; echte Login-/Token-Ausgabe gegengeprüft.
- [x] 2026-12-10: Security-Scan (Code, Docker, CI) durchgeführt; Findings als Abschnitt „Priorität kritisch" in `TASKS.md` konsolidiert, alter Token-Logging-Task dort eingegliedert.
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
