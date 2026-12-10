# GitHub-Workflows: Erkenntnisse und Konventionen

Stand: 2026-12-10. Gilt für alle Workflows unter `.github/workflows/`.
Diese Datei sammelt praxiserprobte Erkenntnisse, damit Workflow-Fehler nicht
erneut debuggt werden müssen.

## Grundsätze

- **Trigger eng halten:** `push` nur auf `main`, PRs nur zum Bauen (kein Push
  in Registries). Ein `push: branches: ["**"]` veröffentlicht sonst Images aus
  jedem Feature-Branch und löst bei jedem Doku-Push einen Multi-Arch-Build aus.
- **Version-Tags nur bauen, wenn sie gepflegt werden.** Ohne saubere Releases
  genügt `main` + `latest`. Wenn `v*.*.*`-Tags genutzt werden, müssen sie im
  Publish-Workflow sowohl als Trigger als auch als Metadaten-Typ
  (`type=ref,event=tag`) hinterlegt sein – sonst bricht Buildx mit
  `tag is needed when pushing to registry` ab.
- **`permissions:` pro Job explizit setzen** (Least Privilege). Ohne Block gilt
  die Repo-Vorgabe (hier `write`); manche Scopes bergen mehr Rechte als nötig.
- **Keine Third-Party-Action für Einzeiler.** Kleinschreibung des Repo-Namens
  o. ä. erledigt `tr` in einem Shell-Step – weniger Supply-Chain-Risiko.
- **Skripte:** `set -euo pipefail`; Ergebnislisten erst in eine Datei schreiben
  und dann `while read … done < datei` verwenden (keine Pipeline/Subshell).
- **Logs sichtbar machen:** Anzahl gefundener Objekte und Löschkandidaten vor
  dem Löschen ausgeben – auch für unbeaufsichtigte Läufe.
- **Aktionen aktuell halten**, zusätzlich SHA-Pinning anstreben (siehe S11 in
  `TASKS.md`). Dependabot deckt `github-actions`, `docker` und `pip` ab
  (Konfiguration: Abschnitt „Dependabot" unten).

## Docker-Build und -Publish (`docker-publish.yml`)

- **`BASE_IMAGE` muss dem `FROM` im `Dockerfile` entsprechen.** Stand dort
  fälschlich `library/alpine:latest`, verglich der Update-Checker ein Image,
  das im Container gar nicht steckt – der Rebuild-Trigger war wirkungslos.
- **Multi-Arch kostet Zeit:** vier Plattformen ≈ 4–5 Minuten pro Push.
- **`arm/v6` ist ein Sonderfall:** `python:3-slim` hat kein offizielles
  arm/v6-Manifest; Docker löst auf das **arm/v5**-Image auf. Das läuft auf
  Raspberry Pi 1/Zero (v5-Binaries sind auf v6 lauffähig) und erscheint im
  Index trotzdem als `linux/arm/v6`.
- **PR-Builds ohne Push:** `push: ${{ github.event_name != 'pull_request' }}`,
  Logins entsprechend mit `if:` absichern.
- **Tag-Pushes nutzen den Workflow aus dem getaggten Commit.** Ein Fix auf
  `main` wirkt nicht rückwirkend für bestehende Tags; der Tag muss nach dem
  Fix neu gesetzt werden. `latest` bleibt per `flavor: latest=false` und
  expliziter `type=raw`-Regel dem Default-Branch vorbehalten.
- **Ein Credential pro Registry:** `DOCKERHUB_TOKEN` gilt für Registry-Login,
  API-Login und Description-Update. Legacy-Passwörter fallen weg.
- **Actions-Stand (12/2026):** checkout v7, setup-python v7, docker/* v4–v7,
  super-linter v7.

## Registry-Cleanup (`docker-cleanup.yml`)

- **GHCR:** `GITHUB_TOKEN` mit `packages: write` darf Versionen über
  `/users/{owner}/packages/container/{paket}/versions` lesen und löschen
  (repo-scoped Token, kein PAT nötig).
- **GHCR-Tags wandern:** Ein neuer Push mit demselben Tag enttagt die alte
  Version; alte Images bleiben nur als untagged Versionen übrig, die gezielt
  per ID gelöscht werden müssen. Paginierung: `gh api --paginate --slurp` und
  die Seiten mit `jq 'add'` zusammenführen.
- **Schutzregel „neueste Version je Tag" hält Müll ewig.** Tags aus
  Dependabot-/Autofix-Branches sind Wegwerfmarker und dürfen ihre Version
  nicht schützen: `select(startswith("dependabot-") | not)`.
- **Docker Hub:** nur **Tags** sind löschbar, keine untagged Digests – das ist
  eine Registry-Einschränkung, kein Skriptfehler. `count` in der API kann dem
  Ergebnis nachhinken (`count=7`, `results=6`).
- **Docker-Hub-API-Login:** `POST https://hub.docker.com/v2/users/login` mit
  `{"username","password"}` liefert ein JWT (`Authorization: JWT …`); das
  `DOCKERHUB_TOKEN` funktioniert dort als Passwort. Tag-Namen vor dem DELETE
  URL-kodieren (`jq -rn --arg t "$NAME" '$t|@uri'`).
- **Versions-Tags nie automatisch löschen** (`^[vV][0-9]`), sonst verschwinden
  veröffentlichte Releases.

## Keepalive (`keep-github-actions-alive.yml`)

- In **öffentlichen** Repos deaktiviert GitHub geplante Workflows nach
  **60 Tagen ohne Repository-Aktivität**; abschaltbar ist das nicht. Der
  Keepalive erzeugt daher einen leeren Commit – die Schwelle muss **< 60**
  bleiben (hier 30 Tage, Puffer für verpasste Sonntagsläufe).
- Die Action committet und pusht selbst ⇒ `permissions: contents: write`.
  Mit `contents: read` sieht man im Log:
  `Permission to … denied to github-actions[bot]` / `The requested URL returned error: 403`.
- Ein Workflow-*Lauf* zählt nicht als Aktivität, ein Commit schon.

## Linter und Tests

- `super-linter` braucht kein PAT; `${{ github.token }}` mit minimalen
  `permissions` genügt. Secrets sind bei PRs aus Forks ohnehin nicht verfügbar.
- `ruff` gehört in `python-tests.yml`, weil `run_tests.sh` sonst nur lokal
  prüft und die CI-Lints von super-linter nicht `ruff.toml` verwenden.
- `pip-audit` gegen `src/requirements.txt` in der CI ergänzen (S9).

## Dependabot (`.github/dependabot.yml`)

- **Vier Einträge:** `pip` für `/src` (`src/requirements.txt`, Laufzeit) und
  `/` (`requirements-dev.txt`, Test/Lint), `github-actions` und `docker`.
  Zeitplan `daily`, `open-pull-requests-limit: 5`, `commit-message.prefix: deps`
  und je eine `groups`-Sammelgruppe – so entsteht pro Ökosystem ein PR statt
  mehrerer Einzel-PRs.
- **Doppelte pip-PRs entstehen durch `-r`:** `requirements-dev.txt` bindet
  `src/requirements.txt` ein, Dependabot löst Includes auf und sieht
  `requests`, `paho-mqtt` und `pytz` in **beiden** Verzeichnissen. Lösung: im
  Root-Eintrag per `ignore` ausschließen – die Pakete bleiben über `/src`
  vollständig abgedeckt, es fehlt kein Update:
  ```yaml
      ignore:
        - dependency-name: "requests"
        - dependency-name: "paho-mqtt"
        - dependency-name: "pytz"
  ```
- **Pflegepflicht:** Wird ein neues Laufzeit-Paket in `src/requirements.txt`
  aufgenommen, muss es in diese `ignore`-Liste. Sonst erscheinen wieder
  Doppel-PRs (kein Datenverlust, nur Rauschen).
- **Alternative dazu:** `-r src/requirements.txt` aus `requirements-dev.txt`
  entfernen und in `run_tests.sh`/CI beide Dateien explizit installieren –
  dann braucht es keine `ignore`-Liste, dafür zwei Anpassungen an den Skripten.
- **Labels müssen existieren:** Dependabot legt keine Labels an. Verwendet
  werden `dependencies`, `python`, `github_actions`, `docker`; fehlende Labels
  werden stillschweigend ignoriert (`gh label create …`).
- **Grenze:** Dependabot aktualisiert Actions nur auf Tags, **nicht auf
  Commit-SHAs** – SHA-Pinning bleibt manuelle Arbeit (oder Renovate).

## Dependency-Review und SECURITY.md

- `actions/dependency-review-action` läuft nur bei `pull_request` und braucht in
  öffentlichen Repos kein GitHub-Advanced-Security-Upgrade.
- **Least Privilege:** `contents: read` genügt, solange der Workflow nicht
  kommentiert (`comment-summary-in-pr: never`). Bei Fork-PRs ist der
  `GITHUB_TOKEN` read-only – `pull-requests: write` würde dort nichts bewirken
  (gleiche Lehre wie W7). Ergebnisse stehen im Job-Log und in der Step-Summary.
- **Schwelle `fail-on-severity: high`:** niedrigere Schwellen machen PRs rot,
  ohne dass akut gehandelt werden muss.
- Der Meldeweg für Sicherheitslücken steht in `SECURITY.md` (GitHub Private
  Vulnerability Reporting über den Security-Tab, keine öffentlichen Issues).
- Dependabot pflegt auch die neue Workflow-Datei (Ökosystem `github-actions`),
  allerdings nur auf Tags – SHA-Pinning bleibt S11.

## Diagnose

```bash
gh run list --workflow <datei>.yml          # letzte Läufe + Status
gh run view <run-id> --log                  # komplettes Log
gh run view <run-id> --log-failed           # nur fehlgeschlagene Schritte
gh workflow run <datei>.yml                 # manuell auslösen (workflow_dispatch)
gh run view <run-id> --log | sed 's/\x1b\[[0-9;]*m//g'   # ANSI-Farben entfernen
```

- Runner ist `ubuntu-latest` (derzeit Ubuntu 26.04) mit **GNU**-Tools:
  `date -u -d "90 days ago"` funktioniert dort, unter macOS braucht es
  `date -u -v-90d`.
- Secrets sind in Logs maskiert (`***`); fehlende Secrets erscheinen als leere
  Strings – ein `if:` auf den Event ist robuster als auf Secret-Inhalt.
