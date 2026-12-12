"""Continuous Data Portal polling over one persistent MQTT connection."""

from __future__ import annotations

import json
import logging
import math
import signal
import socket
import time
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Callable

import paho.mqtt.client as mqtt

from polestar_mqtt.config import ConfigurationError, DataPortalConfig
from polestar_mqtt.openapi_catalog import Endpoint, aggregate_scopes
from polestar_mqtt.operational_status import OperationalStatus, configure_last_will
from polestar_mqtt.polestar_api import (
    CYCLE_DEADLINE_FAILURE, DataPortalAuthenticationError, DataPortalClient,
    DataPortalHttpClient, DataPortalResponseError, TokenProvider, TokenRequestError,
    VehicleNotAuthorizedError,
)
from polestar_mqtt.publisher import load_topic_mapping
from polestar_mqtt.runonce import (
    MQTT_TIMEOUT_SECONDS, ConfirmedPublisher, MqttRunError, describe_mqtt_error,
    fetch_cycle, load_catalog, plan_publications, publish_cycle,
)
from polestar_mqtt.topic_inventory import ManagedTopicInventory


DAILY_CALL_LIMIT = 10_000
# Planned polling may use this share; the rest is reserve for retries and restarts.
PLANNED_CALL_SHARE = 0.8
VEHICLE_CHECK_SECONDS = 3600
# Assumed upper bound for token renewals per day; the real count is measured anyway.
TOKEN_RENEWALS_PER_DAY = 24
AUTH_RETRY_SECONDS = 1800
MQTT_RETRY_SECONDS = 30
HEARTBEAT_SECONDS = 60
FAST_ENDPOINT_ROOTS = frozenset({
    "/telemetry/availability", "/telemetry/battery", "/telemetry/exterior",
    "/telemetry/location", "/telemetry/parking-climatization",
})
logger = logging.getLogger(__name__)


def endpoint_interval(endpoint: Endpoint, config: DataPortalConfig) -> int:
    if endpoint.topic_root in FAST_ENDPOINT_ROOTS:
        return config.polestar_cycle
    return config.polestar_slow_cycle


def estimate_daily_calls(catalog: tuple[Endpoint, ...], config: DataPortalConfig) -> int:
    endpoint_calls = sum(
        math.ceil(86400 / endpoint_interval(endpoint, config)) for endpoint in catalog
    )
    return endpoint_calls + math.ceil(86400 / VEHICLE_CHECK_SECONDS) + TOKEN_RENEWALS_PER_DAY


class CallBudgetError(ConfigurationError):
    """The configured intervals would exceed the documented daily call limit."""


def validate_call_budget(catalog: tuple[Endpoint, ...], config: DataPortalConfig) -> int:
    estimate = estimate_daily_calls(catalog, config)
    allowed = int(DAILY_CALL_LIMIT * PLANNED_CALL_SHARE)
    if estimate > allowed:
        raise CallBudgetError(
            f"Polling plan needs about {estimate} API calls per day; at most {allowed} "
            f"of the {DAILY_CALL_LIMIT} daily calls may be planned. "
            "Increase POLESTAR_CYCLE or POLESTAR_SLOW_CYCLE."
        )
    return estimate


def is_permanent_api_error(error: Exception | None) -> bool:
    """Errors that need user action; retried slowly instead of every cycle."""

    if isinstance(error, (VehicleNotAuthorizedError, DataPortalAuthenticationError)):
        return True
    return isinstance(error, TokenRequestError) and error.status_code in {400, 401}


class MqttConnection:
    """One MQTT session; paho reconnects automatically after the first connect."""

    def __init__(self, config: DataPortalConfig, factory: Callable = mqtt.Client) -> None:
        self.config = config
        self.client = factory(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=True)
        configure_last_will(self.client, config.mqtt_base_topic)
        self.client.connect_timeout = MQTT_TIMEOUT_SECONDS
        self.client.reconnect_delay_set(1, 60)
        if config.mqtt_user:
            self.client.username_pw_set(config.mqtt_user, config.mqtt_password)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.connected = Event()
        # Incremented per accepted CONNACK so the loop can re-announce "online".
        self.generation = 0
        self.loop_running = False
        self.closing = False

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            logger.warning("MQTT connection rejected by broker")
            return
        self.generation += 1
        if self.generation > 1:
            logger.info("MQTT reconnected")
        self.connected.set()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        if self.connected.is_set() and not self.closing:
            logger.warning("MQTT connection lost; reconnecting")
        self.connected.clear()

    def start(self, stop: Event) -> bool:
        """Retry the first connect until it succeeds or a stop is requested."""

        while not stop.is_set():
            try:
                result = self.client.connect(
                    self.config.mqtt_broker, self.config.mqtt_port, self.config.mqtt_keepalive,
                )
                if result == mqtt.MQTT_ERR_SUCCESS:
                    break
                message = "MQTT connection failed"
            except OSError as error:
                message = describe_mqtt_error(error) or (
                    f"MQTT connection failed ({type(error).__name__})"
                )
            logger.error("%s; retrying in %s s", message, MQTT_RETRY_SECONDS)
            stop.wait(MQTT_RETRY_SECONDS)
        if stop.is_set():
            return False
        if self.client.loop_start() != mqtt.MQTT_ERR_SUCCESS:
            raise MqttRunError("MQTT network loop failed")
        self.loop_running = True
        return True

    def stop(self, *, graceful: bool) -> None:
        self.closing = True
        try:
            if graceful:
                self.client.disconnect()
            else:
                # A normal DISCONNECT would cancel the offline will after a failed publish.
                connection = self.client.socket()
                if connection is not None:
                    try:
                        connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        finally:
            if self.loop_running:
                self.client.loop_stop()


class PollingService:
    """Fetch due endpoints each cycle and publish them over the shared connection."""

    def __init__(
        self,
        config: DataPortalConfig,
        inventory: ManagedTopicInventory,
        stop: Event,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        utcnow: Callable[[], datetime] = lambda: datetime.now(UTC),
        mqtt_factory: Callable = mqtt.Client,
    ) -> None:
        self.config = config
        self.inventory = inventory
        self.stop = stop
        self.monotonic = monotonic
        self.utcnow = utcnow
        self.catalog = load_catalog(config)
        self.estimated_daily_calls = validate_call_budget(self.catalog, config)
        self.mapping = load_topic_mapping(config.mqtt_topic_mapping_file, config.mqtt_base_topic)
        self.http = DataPortalHttpClient(config.api_base_url)
        # Backoff waits end early on SIGTERM.
        self.api = DataPortalClient(
            self.http,
            TokenProvider(
                self.http, config.client_id, config.client_secret,
                scope=aggregate_scopes(self.catalog), sleep=stop.wait,
            ),
            config.account_id,
            sleep=stop.wait,
        )
        self.mqtt = MqttConnection(config, mqtt_factory)
        self.next_due = {endpoint.path_template: 0.0 for endpoint in self.catalog}
        self.next_vehicle_check = 0.0
        self.paused_until = 0.0
        self.announced_generation = 0
        self.budget_day = None
        self.budget_base = 0
        self.cycles = 0

    # ---- daily call budget -------------------------------------------------

    def calls_today(self) -> int:
        # The portal does not document its reset time; UTC days are assumed.
        today = self.utcnow().astimezone(UTC).date()
        if today != self.budget_day:
            self.budget_day = today
            self.budget_base = self.http.request_count
        return self.http.request_count - self.budget_base

    def seconds_until_next_day(self) -> float:
        now = self.utcnow().astimezone(UTC)
        tomorrow = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), UTC)
        return max(1.0, (tomorrow - now).total_seconds())

    # ---- status helpers ------------------------------------------------------

    def heartbeat(self) -> None:
        try:
            self.config.health_file.write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            logger.warning("Health file cannot be written")

    def new_status(self) -> tuple[ConfirmedPublisher, OperationalStatus]:
        publisher = ConfirmedPublisher(self.mqtt.client)
        status = OperationalStatus(publisher, self.config)
        status.start()
        self.announced_generation = self.mqtt.generation
        status.publish("api_calls_today", str(self.calls_today()))
        return publisher, status

    def announce_after_reconnect(self) -> None:
        """Replace the broker's offline will with fresh status after a reconnect."""

        if self.mqtt.connected.is_set() and self.mqtt.generation != self.announced_generation:
            try:
                _, status = self.new_status()
                status.publish_errors()
            except MqttRunError:
                logger.warning("MQTT status after reconnect not acknowledged")

    def wait(self, seconds: float) -> None:
        """Interruptible wait that keeps the heartbeat and online status fresh."""

        deadline = self.monotonic() + seconds
        while not self.stop.is_set():
            self.heartbeat()
            self.announce_after_reconnect()
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                return
            self.stop.wait(min(remaining, HEARTBEAT_SECONDS))

    # ---- one polling cycle -------------------------------------------------

    def wait_connected(self, seconds: float) -> bool:
        deadline = self.monotonic() + seconds
        while not self.stop.is_set() and not self.mqtt.connected.is_set():
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                return False
            self.stop.wait(min(remaining, 1.0))
        return self.mqtt.connected.is_set() and not self.stop.is_set()

    def deadline_clock(self) -> float:
        # A stop request makes the cycle deadline expire for the remaining endpoints.
        return math.inf if self.stop.is_set() else self.monotonic()

    def due_endpoints(self, now: float) -> tuple[Endpoint, ...]:
        return tuple(
            endpoint for endpoint in self.catalog if now >= self.next_due[endpoint.path_template]
        )

    def run_cycle(self) -> None:
        now = self.monotonic()
        if now < self.paused_until:
            return
        due = self.due_endpoints(now)
        if not due:
            return
        if not self.wait_connected(MQTT_TIMEOUT_SECONDS):
            # No API calls while results could not be delivered.
            logger.warning("MQTT not connected; skipping Data Portal cycle")
            return
        # Online and credential status become visible before the first API call.
        self.announce_after_reconnect()
        check_vehicle = now >= self.next_vehicle_check
        needed = len(due) + 1 + int(check_vehicle)
        if self.calls_today() + needed > DAILY_CALL_LIMIT:
            self.paused_until = now + self.seconds_until_next_day()
            logger.error("Daily API call limit reached; pausing until the next UTC day")
            _, status = self.new_status()
            status.errors = ["daily_limit_reached"]
            status.publish_errors()
            return
        if check_vehicle:
            # Re-probe endpoints that reported no vehicle data during the last hour.
            self.api.reset_exclusions()

        result = fetch_cycle(
            self.config, self.api, due, check_vehicle=check_vehicle,
            deadline=now + self.config.polestar_cycle, monotonic=self.deadline_clock,
        )
        self.cycles += 1
        self.schedule(due, now, result.failures, result.fatal_error)
        if check_vehicle and result.fatal_error is None:
            self.next_vehicle_check = now + VEHICLE_CHECK_SECONDS

        plan = plan_publications(self.config, self.catalog, self.mapping, self.inventory, result)
        status = None
        try:
            publisher, status = self.new_status()
            count = publish_cycle(publisher, status, self.inventory, plan, result)
        except MqttRunError as error:
            # Pending inventory transactions are resumed by the next successful cycle.
            logger.warning("MQTT publication not confirmed (%s); retrying next cycle", error)
            return
        except Exception as error:
            if error is result.fatal_error:
                logger.error("Data Portal cycle failed (%s)", type(error).__name__)
            elif isinstance(error, DataPortalResponseError):
                logger.warning("Cycle produced no publishable data")
            else:
                if status is not None:
                    try:
                        status.failure(error)
                    except Exception:
                        pass
                raise
            count = 0
        failed = {
            path: name for path, name in result.failures.items()
            if name != "DataPortalEndpointExcludedError"
        }
        print(json.dumps({
            "cycle": self.cycles, "endpoints": len(due), "topics": count,
            "failed_endpoints": len(failed), "api_calls_today": self.calls_today(),
        }), flush=True)

    def schedule(
        self, due: tuple[Endpoint, ...], now: float, failures: dict[str, str],
        fatal_error: Exception | None,
    ) -> None:
        if is_permanent_api_error(fatal_error):
            logger.error(
                "Data Portal access denied (%s); retrying in %s s",
                type(fatal_error).__name__, AUTH_RETRY_SECONDS,
            )
            self.paused_until = now + AUTH_RETRY_SECONDS
            self.next_vehicle_check = 0.0
            return
        for endpoint in due:
            path = endpoint.path_template
            if failures.get(path) == CYCLE_DEADLINE_FAILURE:
                continue
            if fatal_error is not None:
                # A failed fetch is repeated with the next fast cycle.
                self.next_due[path] = now + self.config.polestar_cycle
            else:
                self.next_due[path] = now + endpoint_interval(endpoint, self.config)

    # ---- lifecycle -----------------------------------------------------------

    def run(self) -> None:
        logger.info(
            "Polling %s endpoints (%s fast every %s s, others every %s s); "
            "about %s API calls per day planned",
            len(self.catalog),
            sum(endpoint.topic_root in FAST_ENDPOINT_ROOTS for endpoint in self.catalog),
            self.config.polestar_cycle, self.config.polestar_slow_cycle,
            self.estimated_daily_calls,
        )
        if not self.mqtt.start(self.stop):
            return
        graceful = True
        try:
            while not self.stop.is_set():
                started = self.monotonic()
                self.heartbeat()
                self.run_cycle()
                elapsed = self.monotonic() - started
                self.wait(max(0.0, self.config.polestar_cycle - elapsed))
        finally:
            try:
                if self.mqtt.connected.is_set():
                    ConfirmedPublisher(self.mqtt.client).publish(
                        self.config.mqtt_base_topic.rstrip("/") + "/container/connected",
                        "offline", qos=1, retain=True,
                    )
                else:
                    graceful = False
            except Exception:
                graceful = False
            self.mqtt.stop(graceful=graceful)
            self.http.close()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = DataPortalConfig.from_environment()
    except (ValueError, OverflowError) as error:
        message = str(error) if isinstance(error, ConfigurationError) else "invalid configuration"
        print(f"Data Portal service: {message}")
        return 2
    stop = Event()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signal_number, lambda *_: stop.set())
    try:
        with ManagedTopicInventory(config) as inventory:
            PollingService(config, inventory, stop).run()
    except CallBudgetError as error:
        print(f"Data Portal service: {error}")
        return 2
    except ConfigurationError:
        # File-related messages may name local paths.
        print("Data Portal service: invalid file configuration")
        return 2
    except Exception as error:
        # Transport exceptions can contain credentials, URLs or response data.
        print(f"Data Portal service failed ({type(error).__name__})")
        return 1
    print("Data Portal service stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
