"""Polestar Data Portal API boundary."""

from __future__ import annotations

import math
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Any, Callable
from urllib.parse import quote

import requests

from polestar_mqtt.config import VIN_PATTERN, redact_sensitive_text, validate_api_base_url
from polestar_mqtt.openapi_catalog import Endpoint


DEFAULT_CONNECT_TIMEOUT_SECONDS = 10.0
DEFAULT_READ_TIMEOUT_SECONDS = 30.0
BATTERY_SCOPE = "pdp-telemetry/battery"
TOKEN_EXPIRY_MARGIN_SECONDS = 60.0
TRANSIENT_HTTP_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
TOKEN_TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
# Documented 403 codes that apply to the vehicle, not to a single endpoint scope.
VEHICLE_ACCESS_ERROR_CODES = frozenset({
    "AUTHZ_VIN_UNAUTHORIZED", "AUTHZ_VEHICLE_MARKET_NOT_ELIGIBLE",
})
DEFAULT_MAX_TRANSIENT_RETRIES = 3
DEFAULT_INITIAL_BACKOFF_SECONDS = 1.0
DEFAULT_MAX_BACKOFF_SECONDS = 30.0
CYCLE_DEADLINE_FAILURE = "CycleDeadlineExceeded"
logger = logging.getLogger(__name__)
NO_VEHICLE_DATA_PATTERN = re.compile(r"No .* data is available for this vehicle")


def _error_details(response: requests.Response) -> tuple[str, str]:
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    error = payload.get("error")
    if isinstance(error, dict):
        code, message = error.get("code"), error.get("message")
    else:
        code, message = error, payload.get("error_description")
    return (
        code if isinstance(code, str) and code else "HTTP_ERROR",
        message if isinstance(message, str) and message else "No valid API error message",
    )


def _safe_error_text(value: str, sensitive_values: list[str]) -> str:
    value = redact_sensitive_text(value, *sensitive_values)
    value = re.sub(r"\b[A-HJ-NPR-Z0-9]{17}\b", "[REDACTED]", value, flags=re.IGNORECASE)
    return " ".join(value.split())


def _safe_error_body(value: Any, sensitive: list[str]) -> Any:
    if isinstance(value, dict):
        return {
            _safe_error_text(key, sensitive): (
                "[REDACTED]" if re.sub(r"[^a-z]", "", key.lower()) in {
                    "vin", "clientid", "clientsecret", "accesstoken", "refreshtoken",
                    "authorization", "password", "token", "secret", "accountid",
                } else _safe_error_body(item, sensitive)
            ) for key, item in value.items()
        }
    if isinstance(value, list):
        return [_safe_error_body(item, sensitive) for item in value]
    return _safe_error_text(value, sensitive) if isinstance(value, str) else value


def local_error_state(error: Exception) -> str:
    return json.dumps({"source": "local", "error": {
        "code": type(error).__name__, "message": "Endpoint request or validation failed",
    }})


class TokenProviderError(RuntimeError):
    """Base class for safe token-provider failures."""


class TokenRequestError(TokenProviderError):
    """Raised when the identity service rejects or cannot process a request."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class TokenResponseError(TokenProviderError):
    """Raised when a successful response does not match the token contract."""


class DataPortalRequestError(RuntimeError):
    """Raised when a Data Portal business request is rejected."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class DataPortalAuthenticationError(DataPortalRequestError):
    """Raised when a request remains unauthorized after token renewal."""


class DataPortalBadRequestError(DataPortalRequestError):
    """Raised when the API rejects malformed request parameters."""


class DataPortalForbiddenError(DataPortalRequestError):
    """Raised when the credential lacks scope or vehicle permission."""


class DataPortalNotFoundError(DataPortalRequestError):
    """Raised when the requested vehicle data is unavailable."""


class DataPortalEndpointExcludedError(DataPortalRequestError):
    """Raised without a request for an endpoint excluded during this run."""


class DataPortalRateLimitError(DataPortalRequestError):
    """Raised when rate limiting persists after bounded retries."""


class DataPortalServerError(DataPortalRequestError):
    """Raised when an internal API error persists after bounded retries."""


class DataPortalServiceUnavailableError(DataPortalRequestError):
    """Raised when the vehicle-state provider remains unavailable."""


class DataPortalResponseError(RuntimeError):
    """Raised when a Data Portal response violates its documented contract."""


class VehicleNotAuthorizedError(DataPortalRequestError):
    """Raised when the configured VIN is absent from the account binding."""


@dataclass(frozen=True)
class AccessToken:
    """Validated in-memory representation of one OAuth access token."""

    value: str = field(repr=False)
    token_type: str
    expires_in: float
    expires_at_monotonic: float = field(repr=False)


class DataPortalHttpClient:
    """Small reusable HTTP transport for the Data Portal API.

    Authentication, retries, and response interpretation intentionally remain
    outside this transport and are added by later migration tasks.
    """

    def __init__(
        self,
        base_url: str,
        *,
        session: requests.Session | None = None,
        timeout: tuple[float, float] = (
            DEFAULT_CONNECT_TIMEOUT_SECONDS,
            DEFAULT_READ_TIMEOUT_SECONDS,
        ),
    ) -> None:
        validated_base_url = validate_api_base_url(base_url)
        if timeout[0] <= 0 or timeout[1] <= 0:
            raise ValueError("HTTP timeouts must be greater than zero")

        self.base_url = validated_base_url
        self.timeout = timeout
        self.session = session if session is not None else requests.Session()
        self._owns_session = session is None
        self._sensitive_values: set[str] = set()
        self.request_count = 0
        self.session.headers.setdefault("Accept", "application/json")

    def request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> requests.Response:
        """Send one request using the shared session and default timeouts."""

        if not path.startswith("/"):
            raise ValueError("path must start with '/'")
        kwargs.setdefault("timeout", self.timeout)
        headers = kwargs.get("headers", {})
        body = kwargs.get("json", {})
        self._sensitive_values.update(filter(None, (
            headers.get("Authorization", "").removeprefix("Bearer "),
            headers.get("x-client-id", ""),
            body.get("clientId", ""), body.get("clientSecret", ""),
        )))
        # Every attempt counts towards the portal's daily call limit.
        self.request_count += 1
        response = self.session.request(method, f"{self.base_url}{path}", **kwargs)
        if response.status_code >= 400:
            code, message = _error_details(response)
            sensitive = list(self._sensitive_values)
            endpoint_path = path.split("?", 1)[0].split("#", 1)[0]
            endpoint_path = re.sub(r"(/v1/vehicles/)[^/]+", r"\1{vin}", endpoint_path)
            logger.warning(
                "[%s] %s / %s: %s", _safe_error_text(endpoint_path, sensitive),
                response.status_code,
                _safe_error_text(code, sensitive), _safe_error_text(message, sensitive),
            )
            if code == "DATA_NOT_AVAILABLE" or NO_VEHICLE_DATA_PATTERN.search(message):
                response.endpoint_log_state = (
                    f"{response.status_code} / {_safe_error_text(code, sensitive)}: "
                    f"{_safe_error_text(message, sensitive)}"
                )
            else:
                try:
                    response.endpoint_log_state = json.dumps(
                        _safe_error_body(response.json(), sensitive), ensure_ascii=False,
                    )
                except ValueError:
                    response.endpoint_log_state = local_error_state(
                        DataPortalResponseError(),
                    )
        return response

    def request_token(
        self,
        client_id: str,
        client_secret: str,
        *,
        scope: str = BATTERY_SCOPE,
    ) -> requests.Response:
        """Request an access token with the configured scope snapshot."""

        return self.request(
            "POST",
            "/token",
            json={
                "clientId": client_id,
                "clientSecret": client_secret,
                "scope": scope,
            },
        )

    def close(self) -> None:
        """Close a session created by this client."""

        if self._owns_session:
            self.session.close()

    def __enter__(self) -> DataPortalHttpClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


class TokenProvider:
    """Obtain and cache OAuth tokens using the client-credentials grant."""

    def __init__(
        self,
        http_client: DataPortalHttpClient,
        client_id: str,
        client_secret: str,
        *,
        scope: str = BATTERY_SCOPE,
        monotonic: Callable[[], float] = time.monotonic,
        max_transient_retries: int = DEFAULT_MAX_TRANSIENT_RETRIES,
        initial_backoff: float = DEFAULT_INITIAL_BACKOFF_SECONDS,
        max_backoff: float = DEFAULT_MAX_BACKOFF_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
        random_uniform: Callable[[float, float], float] = random.uniform,
    ) -> None:
        if max_transient_retries < 0:
            raise ValueError("max_transient_retries must not be negative")
        if initial_backoff <= 0 or max_backoff <= 0:
            raise ValueError("backoff values must be greater than zero")
        self._max_transient_retries = max_transient_retries
        self._initial_backoff = initial_backoff
        self._max_backoff = max_backoff
        self._sleep = sleep
        self._random_uniform = random_uniform
        self._http_client = http_client
        self._client_id = client_id
        self._client_secret = client_secret
        self._scope = scope
        self._monotonic = monotonic
        self._token: AccessToken | None = None

    def get_token(self, *, force_refresh: bool = False) -> AccessToken:
        """Return a valid cached token or request a new one before expiry."""

        now = self._monotonic()
        if (
            not force_refresh
            and self._token is not None
            and now
            < self._token.expires_at_monotonic - TOKEN_EXPIRY_MARGIN_SECONDS
        ):
            return self._token

        retries = 0
        while True:
            try:
                self._token = self._request_new_token(self._monotonic())
                return self._token
            except TokenRequestError as error:
                # Credential and request errors are permanent; only outages are retried.
                transient = error.status_code is None or (
                    error.status_code in TOKEN_TRANSIENT_STATUS_CODES
                )
                if not transient or retries >= self._max_transient_retries:
                    raise
                self._sleep(self._random_uniform(
                    0.0, min(self._initial_backoff * (2**retries), self._max_backoff),
                ))
                retries += 1

    def _request_new_token(self, requested_at: float) -> AccessToken:
        try:
            response = self._http_client.request_token(
                self._client_id,
                self._client_secret,
                scope=self._scope,
            )
        except requests.RequestException as error:
            safe_message = redact_sensitive_text(str(error), self._client_secret)
            raise TokenRequestError(
                f"Token request failed: {safe_message or type(error).__name__}"
            ) from error

        payload = self._read_json_object(response)
        if response.status_code != 200:
            error_name = payload.get("error", "token_request_failed")
            description = payload.get("error_description", "request rejected")
            safe_detail = redact_sensitive_text(
                f"{error_name}: {description}",
                self._client_secret,
            )
            raise TokenRequestError(
                f"Token endpoint returned HTTP {response.status_code}: {safe_detail}",
                status_code=response.status_code,
            )

        access_token = payload.get("accessToken")
        token_type = payload.get("tokenType")
        expires_in = payload.get("expiresIn")
        if not isinstance(access_token, str) or not access_token:
            raise TokenResponseError("Token response contains no valid accessToken")
        if not isinstance(token_type, str) or not token_type:
            raise TokenResponseError("Token response contains no valid tokenType")
        if (
            isinstance(expires_in, bool)
            or not isinstance(expires_in, (int, float))
            or expires_in <= 0
        ):
            raise TokenResponseError("Token response contains no valid expiresIn")

        return AccessToken(
            value=access_token,
            token_type=token_type,
            expires_in=float(expires_in),
            expires_at_monotonic=requested_at + float(expires_in),
        )

    @staticmethod
    def _read_json_object(response: requests.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as error:
            raise TokenResponseError("Token endpoint returned invalid JSON") from error
        if not isinstance(payload, dict):
            raise TokenResponseError("Token endpoint returned a non-object JSON response")
        return payload


class DataPortalClient:
    """Authorized client for official Data Portal business endpoints."""

    def __init__(
        self,
        http_client: DataPortalHttpClient,
        token_provider: TokenProvider,
        account_id: str,
        *,
        max_transient_retries: int = DEFAULT_MAX_TRANSIENT_RETRIES,
        initial_backoff: float = DEFAULT_INITIAL_BACKOFF_SECONDS,
        max_backoff: float = DEFAULT_MAX_BACKOFF_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
        random_uniform: Callable[[float, float], float] = random.uniform,
        utcnow: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not account_id.strip():
            raise ValueError("account_id must not be empty")
        if max_transient_retries < 0:
            raise ValueError("max_transient_retries must not be negative")
        if initial_backoff <= 0 or max_backoff <= 0:
            raise ValueError("backoff values must be greater than zero")
        self._http_client = http_client
        self._token_provider = token_provider
        self._account_id = account_id.strip()
        self._max_transient_retries = max_transient_retries
        self._initial_backoff = initial_backoff
        self._max_backoff = max_backoff
        self._sleep = sleep
        self._random_uniform = random_uniform
        self._utcnow = utcnow
        self._excluded_paths: set[str] = set()
        self.endpoint_logs: dict[str, tuple[str, str]] = {}

    def authorization_headers(self, *, force_refresh: bool = False) -> dict[str, str]:
        """Build the required headers without persisting them on the session."""

        token = self._token_provider.get_token(force_refresh=force_refresh)
        return {
            "Accept": "application/json",
            "Authorization": f"{token.token_type} {token.value}",
            "x-client-id": self._account_id,
        }

    def list_vehicles(self) -> list[str]:
        """Return the VINs authorized for the configured account binding."""

        response = self._authorized_get("/v1/vehicles", "Vehicle list")

        try:
            payload = response.json()
        except ValueError as error:
            raise DataPortalResponseError(
                "Vehicle list endpoint returned invalid JSON"
            ) from error
        if not isinstance(payload, dict):
            raise DataPortalResponseError(
                "Vehicle list endpoint returned a non-object JSON response"
            )

        vehicles = payload.get("data")
        if not isinstance(vehicles, list) or any(
            not isinstance(vin, str) or not vin for vin in vehicles
        ):
            raise DataPortalResponseError(
                "Vehicle list response contains no valid data array"
            )
        return vehicles

    def ensure_vehicle_authorized(self, vin: str) -> None:
        """Ensure the configured VIN belongs to the authenticated account."""

        normalized_vin = vin.strip().upper()
        if not normalized_vin:
            raise ValueError("vin must not be empty")
        authorized_vins = {value.upper() for value in self.list_vehicles()}
        if normalized_vin not in authorized_vins:
            raise VehicleNotAuthorizedError(
                "Configured VIN is not authorized for the Data Portal account"
            )

    def get_endpoint(self, endpoint: Endpoint, vin: str) -> dict[str, Any]:
        """Read one catalog operation using the existing authorized transport."""

        response = self._authorized_get(endpoint.request_path(vin), "Vehicle endpoint")
        try:
            payload = response.json()
        except ValueError:
            raise DataPortalResponseError("Vehicle endpoint returned invalid JSON") from None
        if not isinstance(payload, dict):
            raise DataPortalResponseError("Vehicle endpoint returned a non-object response")
        return payload

    def reset_exclusions(self) -> None:
        """Allow endpoints excluded for missing vehicle data to be requested again."""

        self._excluded_paths.clear()

    def get_catalog(
        self, catalog: tuple[Endpoint, ...], vin: str, *,
        deadline: float | None = None, monotonic: Callable[[], float] = time.monotonic,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        """Read endpoints and retain safe diagnostics for requests made in this cycle."""

        responses = {}
        failures = {}
        self.endpoint_logs = {}
        for endpoint in catalog:
            if deadline is not None and monotonic() >= deadline:
                # Skipped without a request; the caller keeps the endpoint due.
                failures[endpoint.path_template] = CYCLE_DEADLINE_FAILURE
                continue
            state = "OK"
            try:
                responses[endpoint.path_template] = self.get_endpoint(endpoint, vin)
            except VehicleNotAuthorizedError:
                raise
            except (DataPortalRequestError, DataPortalResponseError, TokenProviderError) as error:
                if not isinstance(error, DataPortalRequestError) or error.status_code is None:
                    if not isinstance(error, DataPortalEndpointExcludedError):
                        logger.warning(
                            "Data Portal endpoint %s failed (%s)", endpoint.topic_root,
                            type(error).__name__,
                        )
                failures[endpoint.path_template] = type(error).__name__
                if isinstance(error, DataPortalEndpointExcludedError):
                    continue
                state = getattr(error, "endpoint_log_state", local_error_state(error))
            self.endpoint_logs[endpoint.path_template] = (
                state, self._utcnow().astimezone(UTC).isoformat().replace("+00:00", "Z"),
            )
        return responses, failures

    def get_battery(self, vin: str) -> dict[str, Any]:
        """Fetch the official Battery telemetry response for one vehicle."""

        normalized_vin = vin.strip().upper()
        if not VIN_PATTERN.fullmatch(normalized_vin):
            raise ValueError("vin must be a valid 17-character VIN")
        encoded_vin = quote(normalized_vin, safe="")
        response = self._authorized_get(
            f"/v1/vehicles/{encoded_vin}/telemetry/battery",
            "Battery",
        )

        try:
            payload = response.json()
        except ValueError as error:
            raise DataPortalResponseError(
                "Battery endpoint returned invalid JSON"
            ) from error
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            raise DataPortalResponseError(
                "Battery endpoint returned no valid data object"
            )
        self.validate_response_vin(payload, normalized_vin)
        return payload

    def _authorized_get(self, path: str, endpoint_name: str) -> requests.Response:
        if path in self._excluded_paths:
            raise DataPortalEndpointExcludedError("Endpoint excluded for this run")
        transient_retries = 0
        # At most one 401-triggered renewal per request, even across transient errors.
        auth_retry_used = False
        force_refresh = False

        while True:
            try:
                response = self._http_client.request(
                    "GET",
                    path,
                    headers=self.authorization_headers(force_refresh=force_refresh),
                )
            except requests.RequestException as error:
                if transient_retries >= self._max_transient_retries:
                    raise DataPortalRequestError(
                        f"{endpoint_name} request failed after retries: "
                        f"{type(error).__name__}"
                    ) from error
                self._sleep(self._backoff_seconds(transient_retries, None))
                transient_retries += 1
                force_refresh = False
                continue

            if response.status_code == 200:
                return response
            code, message = _error_details(response)
            if response.status_code == 403 and code in VEHICLE_ACCESS_ERROR_CODES:
                self._raise_response_error(response, endpoint_name, VehicleNotAuthorizedError)
            if (
                response.status_code >= 400
                and re.match(r"/v1/vehicles/[^/]+/(telemetry|charging)/", path)
                and NO_VEHICLE_DATA_PATTERN.search(message)
            ):
                self._excluded_paths.add(path)
                self._raise_response_error(response, endpoint_name)
            if response.status_code == 401 and not auth_retry_used:
                auth_retry_used = True
                force_refresh = True
                continue
            if (
                response.status_code in TRANSIENT_HTTP_STATUS_CODES
                and transient_retries < self._max_transient_retries
            ):
                delay = self._backoff_seconds(transient_retries, response)
                if delay is not None:
                    self._sleep(delay)
                    transient_retries += 1
                    force_refresh = False
                    continue
            self._raise_response_error(response, endpoint_name)

    def _raise_response_error(
        self,
        response: requests.Response,
        endpoint_name: str,
        error_type: type[DataPortalRequestError] | None = None,
    ) -> None:
        try:
            if error_type is not None:
                raise error_type(
                    f"{endpoint_name} endpoint denied vehicle access",
                    status_code=response.status_code,
                )
            self._raise_for_status(response.status_code, endpoint_name)
        except DataPortalRequestError as error:
            error.endpoint_log_state = getattr(
                response, "endpoint_log_state", local_error_state(error),
            )
            raise

    def _backoff_seconds(
        self,
        retry_number: int,
        response: requests.Response | None,
    ) -> float | None:
        """Return the next delay, or None when Retry-After exceeds the backoff cap."""

        maximum = min(
            self._initial_backoff * (2**retry_number),
            self._max_backoff,
        )
        delay = self._random_uniform(0.0, maximum)
        if response is not None:
            retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
            if retry_after is not None:
                # Long waits (e.g. an exhausted daily quota) are left to the next cycle.
                if retry_after > self._max_backoff:
                    return None
                delay = max(delay, retry_after)
        return delay

    def _parse_retry_after(self, value: str | None) -> float | None:
        if value is None:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                return None
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return max(
                0.0,
                (retry_at.astimezone(UTC) - self._utcnow().astimezone(UTC)).total_seconds(),
            )

    @staticmethod
    def _raise_for_status(status_code: int, endpoint_name: str) -> None:
        error_types: dict[int, type[DataPortalRequestError]] = {
            400: DataPortalBadRequestError,
            401: DataPortalAuthenticationError,
            403: DataPortalForbiddenError,
            404: DataPortalNotFoundError,
            429: DataPortalRateLimitError,
            500: DataPortalServerError,
            502: DataPortalServiceUnavailableError,
            503: DataPortalServiceUnavailableError,
            504: DataPortalServiceUnavailableError,
        }
        error_type = error_types.get(status_code, DataPortalRequestError)
        raise error_type(
            f"{endpoint_name} endpoint returned HTTP {status_code}",
            status_code=status_code,
        )

    @staticmethod
    def validate_response_vin(
        battery_response: dict[str, Any],
        expected_vin: str,
    ) -> None:
        meta = battery_response.get("meta")
        if not isinstance(meta, dict):
            raise DataPortalResponseError(
                "Battery response contains no valid metadata object"
            )

        response_vins = (meta.get("vin"), battery_response["data"].get("vin"))
        present_vins = [vin for vin in response_vins if vin is not None]
        if not present_vins or any(not isinstance(vin, str) for vin in present_vins):
            raise DataPortalResponseError("Battery response contains no valid VIN")
        if any(vin.strip().upper() != expected_vin for vin in present_vins):
            raise DataPortalResponseError(
                "Battery response VIN does not match the requested vehicle"
            )

    @staticmethod
    def extract_soc(battery_response: dict[str, Any]) -> float:
        """Extract a finite State of Charge percentage in the range 0..100."""

        battery_data = battery_response.get("data")
        if not isinstance(battery_data, dict):
            raise DataPortalResponseError(
                "Battery response contains no valid data object"
            )
        soc = battery_data.get("batteryChargeLevelPercentage")
        if isinstance(soc, bool) or not isinstance(soc, (int, float)):
            raise DataPortalResponseError(
                "Battery response contains no numeric charge level"
            )
        normalized_soc = float(soc)
        if not math.isfinite(normalized_soc) or not 0 <= normalized_soc <= 100:
            raise DataPortalResponseError(
                "Battery charge level must be between 0 and 100"
            )
        return normalized_soc

    @staticmethod
    def extract_source_timestamp(
        battery_response: dict[str, Any],
    ) -> datetime | None:
        """Return an optional protobuf telemetry timestamp as UTC datetime."""

        battery_data = battery_response.get("data")
        if not isinstance(battery_data, dict):
            raise DataPortalResponseError(
                "Battery response contains no valid data object"
            )
        timestamp = battery_data.get("timestamp")
        if timestamp is None:
            return None
        if not isinstance(timestamp, dict):
            raise DataPortalResponseError("Battery timestamp must be an object")

        seconds = timestamp.get("seconds")
        nanos = timestamp.get("nanos", 0)
        try:
            parsed_seconds = int(seconds)
        except (TypeError, ValueError) as error:
            raise DataPortalResponseError(
                "Battery timestamp contains invalid seconds"
            ) from error
        if isinstance(nanos, bool) or not isinstance(nanos, int) or not 0 <= nanos < 1_000_000_000:
            raise DataPortalResponseError(
                "Battery timestamp contains invalid nanoseconds"
            )
        try:
            return datetime.fromtimestamp(parsed_seconds, UTC) + timedelta(
                microseconds=nanos // 1_000
            )
        except (OverflowError, OSError, ValueError) as error:
            raise DataPortalResponseError(
                "Battery timestamp is outside the supported range"
            ) from error
