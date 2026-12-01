# Polestar_2_MQTT_Docker
Docker Container with gateway between Polestar API and MQTT

Credits to Niklas Vieth (@hniklasvieth) for the great work on the Polestar SoC iOS Medium Widget (https://github.com/niklasvieth/polestar-ios-medium-widget).

This Software is based on this work and partly made with ChatGPT 4.0.

The initial prompt for ChatGPT was taken from @demichve on the German Polestar Forum (https://polestar.fans/t/soc-medium-homescreen-widget-ios/17121/41?u=consulitas). Just because this was currently running on my phone. :-)

If ChatGPT has been involved in development steps here, this will be shown in the comments to corresponding commits in this repository.

Heads up: This is work in progress, but now usable.
* Pull requests welcome!
* Issues welcome!

## Configuration files

This project now uses two local env files:

* `.env`: shared credentials and sensitive values for Docker Compose and `run_local.sh`
* `.env_local`: local runtime values used by `run_local.sh`

Both files are ignored by git. Versionable templates are provided as `.env.example` and `.env_local.example`.

### `.env`

Used by:
* `docker compose`
* `./run_local.sh`

Typical content:

```env
POLESTAR_ACCOUNT_ID="12345678-1234-1234-1234-123456789abc"
POLESTAR_CLIENT_ID="your-client-id"
POLESTAR_CLIENT_SECRET="your-client-secret"
POLESTAR_CLIENT_SECRET_EXPIRES_AT="2099-12-31"
POLESTAR_VIN="LPSVS000000000000"

MQTT_USER=""
MQTT_PASSWORD=""
```

Notes:
* keep `MQTT_USER` and `MQTT_PASSWORD` empty if your broker has no login
* use the portal's `YYYY-MM-DD` format for `POLESTAR_CLIENT_SECRET_EXPIRES_AT`
#### Register and obtain Data Portal credentials

1. Open the [Polestar Data Portal](https://data-portal.polestar.com/) and sign in or complete the
   registration offered by the portal.
2. Open the API credentials area. The documentation is available at
   [API Documentation](https://data-portal.polestar.com/de/api-credentials/docs).
3. In the **API Documentation** tab, copy **Account ID / x-client-id** to
   `POLESTAR_ACCOUNT_ID`.
4. In the **API Credential** tab, generate a client credential.
5. Copy **App client ID** to `POLESTAR_CLIENT_ID` and **Client secret** to
   `POLESTAR_CLIENT_SECRET`.
6. Copy the date shown as **Expires on YYYY-MM-DD (90 days)** to
   `POLESTAR_CLIENT_SECRET_EXPIRES_AT`. Generate a replacement credential before this date.
7. Enter the vehicle's 17-character VIN as `POLESTAR_VIN`.
8. Optionally set `POLESTAR_MODEL` (for example `Polestar 2`). Endpoints that the OpenAPI
   specification marks as unsupported for this model (`x-supported-models`) are then neither
   requested nor included in the token scope, which saves API calls from the daily limit.
   Leave it empty to request every endpoint.

The App client ID identifies the API application. The Account ID is a separate value used as the
required `x-client-id` header for vehicle and telemetry requests.

### `.env_local`

Used by:
* `./run_local.sh`

Typical content:

```env
TZ="Europe/Berlin"
POLESTAR_CYCLE="270"
MQTT_BROKER="mqtt.example.local"
MQTT_PORT="1883"
MQTT_BASE_TOPIC="polestar2"
```

Notes:
* this file is only needed for local non-container execution

## Local overrides

The container mounts `./local-files` to `/local-files`. Optional overrides are
`Polestar_DataPortalAPI.json` and `mqtt_topic_mapping.csv` (see its sample file).
The container user (UID 999) needs write access to this directory for the topic inventory.
Keep both the inventory and its adjacent `.lock` file in this shared directory.
Container restart and replacement preserve pending operations; a read-only mount stops
the run before network access. See the [container persistence acceptance record](documentation/Migration-Tasks-Data-Portal-API.md#m62--bestätigte-veröffentlichung-und-dauerhaftes-topic-inventar).

## Docker startup

1. install Docker: https://docs.docker.com/engine/install/
2. download `docker-compose_example.yml`
3. rename it to `docker-compose.yml` (remove `_example`)
4. create `.env` from `.env.example`
5. optionally create `local-files/mqtt_topic_mapping.csv` from its sample
6. edit the remaining values under `environment:` in `docker-compose.yml`
7. build and run this branch with `docker compose up --build`

The compose setup mounts `./local-files` into the container automatically.
The container polls continuously and restarts automatically (`restart: unless-stopped`).
Battery, location, availability, exterior and parking climatization are read every
`POLESTAR_CYCLE` seconds (default 270); all other endpoints every `POLESTAR_SLOW_CYCLE`
seconds (default 1800). This plans about 2,100 of the portal's 10,000 daily API calls;
intervals that would plan more than 8,000 are rejected at startup. The calls used today
are published to `<MQTT_BASE_TOPIC>/container/api_calls_today`. The Docker healthcheck
reports unhealthy if the polling loop has not refreshed its heartbeat for 15 minutes.
See [continuous operation](doc/operations.md#dauerbetrieb-polling).
Separate openWB forwarding remains pending.

## Local startup

1. create `.env` from `.env.example`
2. create `.env_local` from `.env_local.example`
3. adjust both files to your environment
4. run `./run_local.sh` (continuous polling; stop with Ctrl+C)

`run_local.sh` creates `.venv` if needed, installs Python dependencies, and then starts the app locally.
A local broker such as Mosquitto (`brew install mosquitto`, then `mosquitto -v`) works for
development with `MQTT_BROKER="localhost"`.

For a single cycle instead of continuous polling, use:

```bash
./run_local.sh runonce
```

This is mainly intended for a local end-to-end check.

For an authentication-only development check against the official Data Portal API, use:

```bash
./run_local.sh auth-check
```

This mode only requests an OAuth token. It does not
connect to vehicle, telemetry, MQTT, or openWB endpoints. `./run_auth_check.sh` remains available
as a convenience wrapper for the same mode.

For one Data Portal read followed by confirmed MQTT output, use:

```bash
./run_local.sh runonce-DataPortalAPI
```

This mode authenticates, checks vehicle authorization, validates Battery SoC and publishes successful
responses from the OpenAPI endpoint catalog retained with QoS 1 under their
dynamic topic roots, including `<MQTT_BASE_TOPIC>/telemetry/battery`. It exits successfully only after the broker acknowledges
every publication. The console reports only success and the topic count; credentials, tokens,
VIN and measurement values are not printed. The MQTT payload includes the API's vehicle data.

Local runs load `.env` and `.env_local`; the MQTT settings in `.env_local` must point to the
intended broker and test topic. Local runs do not read `docker-compose.yml`.
Optional JSON-path mappings are loaded from `local-files/mqtt_topic_mapping.csv`, or from
`MQTT_TOPIC_MAPPING_FILE` if set. Absolute mapping targets use their exact configured topic.
Topic names and pending publications are journaled in
`local-files/mqtt_topic_state.json` (override with `MQTT_TOPIC_STATE_FILE`).
The parent directory must be writable. After a valid endpoint response, obsolete owned
topics are deleted with acknowledged retained QoS 1 publishes. The inventory is bound to
the broker and publisher; older unbound inventories never authorize deletions.
Interrupted operations resume on the next successful read. Publisher instances must own
disjoint topic namespaces or share the same locked inventory. See the
[inventory and recovery rules](doc/README.md#data-portal-ausgabe-dynamischer-topic-baum).
See [the mapping documentation](doc/README.md#data-portal-mapping-json-pfad-zu-zusätzlichem-mqtt-topic).

`./run_soc_check.sh`, `./run_local.sh soc-check`, and `python -m polestar_mqtt.soc_check`
are compatibility entry points for this same command and **now also publish to MQTT**.
`./run_local.sh runonce` runs one Data Portal cycle; `./run_local.sh` (mode `run`) polls
continuously. Neither forwards separately to the openWB broker. Both publish
[operational status and an offline LWT](doc/operations.md#mqtt-betriebsstatus-des-einmallaufs);
a completed one-shot run is expected to report `offline`.

## Unit tests

Unit tests are based on `pytest` and mock all external dependencies such as the Polestar API and MQTT brokers.

Quick start:
1. run `./run_tests.sh`

This script creates or reuses `.venv`, installs the test dependencies from `requirements-dev.txt`, runs `pytest`, and then starts a local end-to-end check with `./run_local.sh runonce` when `.env` and `.env_local` are available.
If one of these files is missing, the end-to-end step is skipped with a clear message.

The separate [MQTT integration checks](tests/integration/README.md) use a temporary
loopback-only Mosquitto broker and synthetic API data. They are skipped by default
and can be enabled explicitly with `POLESTAR_MQTT_INTEGRATION=1`.

You can also call pytest directly:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Current focus of the test suite:
* Data Portal configuration, credential expiry, OAuth and HTTP transport
* OpenAPI endpoint catalog, response validation and diagnostics
* Dynamic MQTT topics, optional mappings and topic inventory

## Security

* Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).
* Pull requests are checked by a dependency review workflow; CI additionally runs
  `pip-audit` against the runtime requirements.
* The Docker build context is limited by [.dockerignore](.dockerignore): `.env*`,
  `local-files`, `state`, virtual environments and caches never reach the image
  or the CI cache.

Discussions (in german ) here:
https://polestar.fans/t/polestar-api-zu-mqtt-im-container/18589

## Migration from the old API

Polestar ID/password login, GraphQL queries, the old Node-RED example and their
tests have been removed. Existing local credentials and override files are not modified;
email/password and GraphQL overrides are no longer used. Configure Data Portal credentials
instead. MQTT consumers must use the dynamic topics or explicit CSV mappings.
Separate forwarding to an openWB broker is not implemented in the current runtime.
The `soc-check` aliases remain available for existing development commands.
