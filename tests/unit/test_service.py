"""Unit tests for the continuous polling service."""

from __future__ import annotations

import logging
import socket
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import Mock

import pytest

from polestar_mqtt import healthcheck, service
from polestar_mqtt.config import DEFAULT_POLESTAR_API_BASE_URL, DataPortalConfig
from polestar_mqtt.topic_inventory import ManagedTopicInventory


VIN = "LPSVS000000000000"
BASE = DEFAULT_POLESTAR_API_BASE_URL
TOKEN_URL = f"{BASE}/token"
VEHICLES_URL = f"{BASE}/v1/vehicles"


class FakeClock:
    def __init__(self) -> None:
        self.value = 1000.0
        self.utc = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds
        self.utc += timedelta(seconds=seconds)


class FakeStop:
    """Stop flag whose waits only advance the fake clock, so tests never sleep."""

    def __init__(self, clock: FakeClock | None = None) -> None:
        self.flag = False
        self.clock = clock

    def is_set(self) -> bool:
        return self.flag

    def set(self) -> None:
        self.flag = True

    def wait(self, timeout: float | None = None) -> bool:
        if self.clock is not None and timeout:
            self.clock.advance(timeout)
        return self.flag


def make_config(tmp_path, **overrides) -> DataPortalConfig:
    return DataPortalConfig.from_environment({
        "POLESTAR_CLIENT_ID": "client-id",
        "POLESTAR_CLIENT_SECRET": "client-secret",
        "POLESTAR_CLIENT_SECRET_EXPIRES_AT": "2099-12-31",
        "POLESTAR_ACCOUNT_ID": "fixture-account",
        "POLESTAR_VIN": VIN,
        "POLESTAR_MODEL": "Polestar 2",
        "POLESTAR_OPENAPI_FILE": str(tmp_path / "missing-openapi.json"),
        "MQTT_BASE_TOPIC": "polestar2-test",
        "MQTT_TOPIC_MAPPING_FILE": str(tmp_path / "mapping.csv"),
        "MQTT_TOPIC_STATE_FILE": str(tmp_path / "state.json"),
        "POLESTAR_HEALTH_FILE": str(tmp_path / "health"),
        **overrides,
    })


def make_mqtt_client() -> Mock:
    client = Mock()
    info = Mock(rc=0)
    info.is_published.return_value = True
    client.publish.return_value = info
    client.connect.return_value = 0
    client.loop_start.return_value = 0
    return client


def published(client: Mock) -> dict[str, str]:
    return {call.args[0]: call.args[1] for call in client.publish.call_args_list}


def endpoint_requests(requests_mock) -> list[str]:
    return [r.path for r in requests_mock.request_history if "/v1/vehicles/" in r.path]


@pytest.fixture
def setup(tmp_path, requests_mock):
    requests_mock.post(TOKEN_URL, json={
        "accessToken": "access-token-value", "expiresIn": 3600, "tokenType": "Bearer",
    })
    requests_mock.get(VEHICLES_URL, json={"data": [VIN]})
    config = make_config(tmp_path)
    for endpoint in service.load_catalog(config):
        requests_mock.get(BASE + endpoint.request_path(VIN), json={"data": {"value": 1}})
    requests_mock.get(f"{BASE}/v1/vehicles/{VIN}/telemetry/battery", json={
        "data": {"vin": VIN, "batteryChargeLevelPercentage": 50},
        "meta": {"vin": VIN, "domain": "battery"},
    })
    client = make_mqtt_client()
    clock = FakeClock()
    stop = FakeStop(clock)
    inventory = ManagedTopicInventory(config)
    inventory.__enter__()
    polling = service.PollingService(
        config, inventory, stop, monotonic=clock, utcnow=lambda: clock.utc,
        mqtt_factory=Mock(return_value=client),
    )
    polling.mqtt._on_connect(client, None, None, Mock(is_failure=False), None)
    yield polling, client, clock, requests_mock
    inventory.__exit__(None, None, None)


# ---- call budget -------------------------------------------------------------

# Die Standardintervalle bleiben für einen Polestar 2 deutlich unter dem Tageslimit.
def test_default_plan_fits_daily_limit(tmp_path):
    config = make_config(tmp_path)
    catalog = service.load_catalog(config)

    # Arrange/Act: 5 schnelle Endpunkte alle 270 s, 9 langsame alle 1800 s.
    estimate = service.validate_call_budget(catalog, config)

    # Assert: 5*320 + 9*48 + 24 Fahrzeugprüfungen + 24 Token-Erneuerungen.
    assert estimate == 1600 + 432 + 24 + 24


# Zu kurze Intervalle werden beim Start mit nachvollziehbarer Zahl abgelehnt.
def test_too_short_cycles_are_rejected(tmp_path):
    config = make_config(tmp_path, POLESTAR_CYCLE="10", POLESTAR_SLOW_CYCLE="10")

    with pytest.raises(service.CallBudgetError, match="API calls per day"):
        service.validate_call_budget(service.load_catalog(config), config)


# ---- scheduling --------------------------------------------------------------

# Der erste Zyklus liest alles; danach nur schnelle Endpunkte bis zum langsamen Intervall.
def test_fast_and_slow_endpoints_follow_their_intervals(setup):
    polling, _, clock, requests_mock = setup

    polling.run_cycle()
    first = endpoint_requests(requests_mock)
    assert len(first) == len(polling.catalog)

    requests_mock.reset_mock()
    clock.advance(270)
    polling.run_cycle()
    second = endpoint_requests(requests_mock)
    assert sorted(p.split(VIN.lower())[1] for p in second) == sorted(service.FAST_ENDPOINT_ROOTS)

    requests_mock.reset_mock()
    clock.advance(1800)
    polling.run_cycle()
    assert len(endpoint_requests(requests_mock)) == len(polling.catalog)


# Token und Fahrzeugliste werden nicht in jedem Zyklus erneut abgefragt.
def test_token_and_vehicle_list_are_reused_across_cycles(setup):
    polling, _, clock, requests_mock = setup

    for _ in range(4):
        polling.run_cycle()
        clock.advance(270)

    paths = [r.path for r in requests_mock.request_history]
    assert paths.count("/eu-north-1/data-portal/m2m/token") == 1
    assert paths.count("/eu-north-1/data-portal/m2m/v1/vehicles") == 1


# Ein Zyklus veröffentlicht Betriebsstatus samt Tageszähler der API-Calls.
def test_cycle_publishes_status_and_call_counter(setup):
    polling, client, _, requests_mock = setup

    polling.run_cycle()

    topics = published(client)
    assert topics["polestar2-test/container/connected"] == "online"
    assert topics["polestar2-test/container/api_calls_today"] == str(
        len(requests_mock.request_history)
    )
    assert topics["polestar2-test/telemetry/battery/data/batteryChargeLevelPercentage"] == "50"


# Ohne MQTT-Verbindung werden keine API-Calls verbraucht.
def test_no_api_calls_while_mqtt_disconnected(setup):
    polling, client, _, requests_mock = setup
    polling.mqtt._on_disconnect(client, None, None, Mock(), None)

    polling.run_cycle()

    assert requests_mock.call_count == 0


# ---- error handling ----------------------------------------------------------

# Eine fehlende Fahrzeugberechtigung pausiert den Abruf langsam statt jeden Zyklus.
def test_permanent_access_error_pauses_polling(setup):
    polling, client, clock, requests_mock = setup
    requests_mock.get(VEHICLES_URL, json={"data": []})

    polling.run_cycle()
    assert published(client)["polestar2-test/container/last_exception"] == (
        "VehicleNotAuthorizedError"
    )

    requests_mock.reset_mock()
    clock.advance(270)
    polling.run_cycle()
    assert requests_mock.call_count == 0

    clock.advance(service.AUTH_RETRY_SECONDS)
    polling.run_cycle()
    assert requests_mock.call_count > 0


# Ein temporärer Totalausfall wird mit dem nächsten schnellen Zyklus wiederholt.
def test_transient_failure_retries_all_endpoints_next_fast_cycle(setup):
    polling, _, clock, requests_mock = setup
    requests_mock.get(VEHICLES_URL, status_code=503)

    polling.run_cycle()
    assert endpoint_requests(requests_mock) == []

    requests_mock.get(VEHICLES_URL, json={"data": [VIN]})
    requests_mock.reset_mock()
    clock.advance(270)
    polling.run_cycle()
    assert len(endpoint_requests(requests_mock)) == len(polling.catalog)


# Bei erreichtem Tageslimit wird ohne API-Call pausiert und der Grund publiziert.
def test_daily_limit_pauses_until_next_day(setup):
    polling, client, clock, requests_mock = setup
    polling.calls_today()
    polling.http.request_count = service.DAILY_CALL_LIMIT - 3

    polling.run_cycle()

    assert requests_mock.call_count == 0
    assert published(client)["polestar2-test/container/last_error"] == "daily_limit_reached"
    clock.advance(12 * 3600 + 1)
    polling.run_cycle()
    assert requests_mock.call_count > 0


# Wegen Zyklusfrist übersprungene Endpunkte bleiben fällig.
def test_deadline_skipped_endpoints_stay_due(setup):
    polling, _, clock, _ = setup
    due = polling.due_endpoints(clock())
    skipped = due[0].path_template

    polling.schedule(due, clock(), {skipped: service.CYCLE_DEADLINE_FAILURE}, None)

    assert polling.next_due[skipped] == 0.0
    assert polling.next_due[due[1].path_template] > clock()


# Unerwartete Fehler beim Veröffentlichen (z. B. Inventar) beenden den Dienst.
def test_unexpected_publication_error_is_raised(setup, monkeypatch):
    polling, _, _, _ = setup

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(polling.inventory, "begin", fail)
    with pytest.raises(OSError):
        polling.run_cycle()


# Ein nicht bestätigter MQTT-Publish beendet den Dienst nicht.
def test_unconfirmed_publish_is_retried_next_cycle(setup):
    polling, client, _, _ = setup
    client.publish.return_value.is_published.return_value = False

    polling.run_cycle()


# ---- MQTT lifecycle ----------------------------------------------------------

# Ein nicht auflösbarer Broker wird verständlich gemeldet und erneut versucht.
def test_mqtt_start_retries_with_clear_message(tmp_path, caplog):
    client = make_mqtt_client()
    client.connect.side_effect = [socket.gaierror(8, "nodename"), 0]
    connection = service.MqttConnection(make_config(tmp_path), Mock(return_value=client))

    with caplog.at_level(logging.ERROR):
        assert connection.start(FakeStop()) is True

    assert "MQTT broker host could not be resolved" in caplog.text
    assert client.connect.call_count == 2
    client.loop_start.assert_called_once()


# Nach einem Reconnect wird der Online-Status erneut publiziert (ersetzt das LWT).
def test_reconnect_republishes_online_status(setup):
    polling, client, _, _ = setup
    polling.run_cycle()
    client.publish.reset_mock()

    polling.mqtt._on_disconnect(client, None, None, Mock(), None)
    polling.mqtt._on_connect(client, None, None, Mock(is_failure=False), None)
    polling.announce_after_reconnect()

    assert published(client)["polestar2-test/container/connected"] == "online"


# Ein Stopp-Signal beendet die Schleife mit Offline-Status und regulärem Disconnect.
def test_stop_publishes_offline_and_disconnects(setup, monkeypatch):
    polling, client, _, _ = setup
    original = polling.run_cycle

    def cycle_then_stop():
        original()
        polling.stop.set()

    monkeypatch.setattr(polling, "run_cycle", cycle_then_stop)
    polling.run()

    assert client.publish.call_args_list[-1].args[:2] == (
        "polestar2-test/container/connected", "offline",
    )
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()


# Der Heartbeat wird geschrieben und vom Healthcheck als frisch erkannt.
def test_heartbeat_satisfies_healthcheck(setup):
    polling, _, _, _ = setup

    polling.heartbeat()

    assert healthcheck.check(polling.config.health_file, 60)


@pytest.mark.parametrize(("content", "expected"), [
    ("1000", True), ("100", False), ("not-a-number", False), (None, False),
])
# Der Healthcheck verlangt einen lesbaren, ausreichend frischen Zeitstempel.
def test_healthcheck_age(tmp_path, content, expected):
    path = tmp_path / "health"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert healthcheck.check(path, 300, now=1100) is expected


# Ein echtes Event bricht Wartezeiten bei Stopp sofort ab.
def test_wait_connected_returns_on_stop(setup):
    polling, client, _, _ = setup
    polling.stop = Event()
    polling.stop.set()
    polling.mqtt._on_disconnect(client, None, None, Mock(), None)

    assert polling.wait_connected(30) is False


# Ein beabsichtigtes Trennen beim Beenden wird nicht als Verbindungsverlust gemeldet.
def test_graceful_stop_is_not_logged_as_connection_loss(setup, caplog):
    polling, client, _, _ = setup

    with caplog.at_level(logging.WARNING):
        polling.mqtt.stop(graceful=True)
        polling.mqtt._on_disconnect(client, None, None, Mock(), None)

    assert "connection lost" not in caplog.text


# Online- und Credential-Status stehen vor dem ersten API-Call bereit.
def test_status_is_published_before_first_api_call(setup):
    polling, client, _, requests_mock = setup
    calls_at_publish = []
    original = client.publish.side_effect

    def record(topic, *args, **kwargs):
        if topic.endswith("/container/connected"):
            calls_at_publish.append(requests_mock.call_count)
        return client.publish.return_value if original is None else original(topic)

    client.publish.side_effect = record
    polling.run_cycle()

    assert calls_at_publish[0] == 0


# Ein erfolgreicher Reconnect wird sichtbar protokolliert, der erste Connect nicht.
def test_reconnect_is_logged(setup, caplog):
    polling, client, _, _ = setup

    with caplog.at_level(logging.INFO):
        polling.mqtt._on_disconnect(client, None, None, Mock(), None)
        polling.mqtt._on_connect(client, None, None, Mock(is_failure=False), None)

    assert "MQTT connection lost; reconnecting" in caplog.text
    assert "MQTT reconnected" in caplog.text
