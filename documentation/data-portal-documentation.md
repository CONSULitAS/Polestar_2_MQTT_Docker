# Polestar Data Portal API Documentation

M2M and Telemetry APIs for the Polestar data portal.
Converted from the Polestar data portal web documentation ("API Credentials → Docs"). Account-specific values have been removed.

## Overview

| Item | Value |
|---|---|
| Base URL | `https://pc-api.polestar.com/eu-north-1/data-portal/m2m` |
| Account ID / `x-client-id` | `<your-account-id>` (shown in the data portal; do not commit) |
| Raw OpenAPI spec | `/de/api-credentials/docs/openapi` (on the Polestar website; bundled copy: `api/Polestar_DataPortalAPI.json`) |
| Rate limit | Max. **10,000 API calls per client, per day** |
| Authentication | `Authorization: Bearer <accessToken>` on every request |

### Endpoint summary

| Method | Path | Scope | Vehicles |
|---|---|---|---|
| POST | `/token` | – | – |
| GET | `/v1/vehicles` | – | All |
| GET | `/v1/vehicles/{vin}/telemetry/availability` | `pdp-telemetry/availability` | All |
| GET | `/v1/vehicles/{vin}/telemetry/battery` | `pdp-telemetry/battery` | All |
| GET | `/v1/vehicles/{vin}/telemetry/exterior` | `pdp-telemetry/exterior` | All |
| GET | `/v1/vehicles/{vin}/telemetry/health` | `pdp-telemetry/health` | All |
| GET | `/v1/vehicles/{vin}/telemetry/location` | `pdp-telemetry/location` | All |
| GET | `/v1/vehicles/{vin}/telemetry/odometer` | `pdp-telemetry/odometer` | All |
| GET | `/v1/vehicles/{vin}/telemetry/parking-climatization` | `pdp-telemetry/parkingClimatization` | All |
| GET | `/v1/vehicles/{vin}/telemetry/pre-cleaning` | `pdp-telemetry/preCleaning` | All |
| GET | `/v1/vehicles/{vin}/charging/amp-limit` | `pdp-charging/ampLimit` | Polestar 2 |
| GET | `/v1/vehicles/{vin}/charging/charge-locations` | `pdp-charging/chargeLocations` | Polestar 3 |
| GET | `/v1/vehicles/{vin}/charging/charge-now` | `pdp-charging/overrideChargeTimer` | All |
| GET | `/v1/vehicles/{vin}/charging/global-charge-timer` | `pdp-charging/globalChargeTimer` | Polestar 2, Polestar 4 |
| GET | `/v1/vehicles/{vin}/charging/is-at-charge-location` | `pdp-charging/isAtChargeLocation` | Polestar 3 |
| GET | `/v1/vehicles/{vin}/charging/parking-climate-timer` | `pdp-charging/parkingClimateTimer` | All |
| GET | `/v1/vehicles/{vin}/charging/target-soc` | `pdp-charging/targetSoc` | All |

---

## Common conventions

### Request parameters (all `/v1/vehicles/{vin}/...` endpoints)

| Name | In | Required | Description |
|---|---|---|---|
| `vin` | path | yes | Vehicle Identification Number the request targets. Case-insensitive. |

Headers `x-client-id` / `x-delegated-account-id`: see [Discover available vehicles](#get-v1vehicles).

### Optional fields

For all vehicle data endpoints: *The vehicle reports each value independently and anything it has not reported is left out of the response, so every field is optional unless marked required.*

### Common types

**`Timestamp`** (object)

| Field | Type | Description |
|---|---|---|
| `seconds` | string | Whole seconds since the Unix epoch. |
| `nanos` | number | Nanosecond part of the timestamp. |

**`TimeOfDay`** (object)

| Field | Type | Description |
|---|---|---|
| `hour` | number | |
| `minute` | number | |
| `timeZone.offsetMinutes` | number | Minutes offset from UTC that this time was set in. |

**`SettingMetadata`** (object, used by charging settings)

| Field | Type | Description |
|---|---|---|
| `id` | string | |
| `updatedAt` | string | |
| `updatedAtTimestamp` | Timestamp | |
| `source` | string | |
| `syncStatus.value` | string | Whether the vehicle has acknowledged this setting yet. |
| `syncStatus.message` | string | |
| `sourceUpdatedAt` | string | |
| `sourceUpdatedAtTimestamp` | Timestamp | |

### Common response envelope (vehicle data endpoints)

```text
data            object   REQUIRED
  vin           string   REQUIRED
  ...           endpoint-specific fields (see below)
  metaReceivedAt string  When the backend received this (telemetry) event.
  metaEventId    string  Source event identifier for this (telemetry) update.
meta            object   REQUIRED
  vin           string   REQUIRED
  domain        string   REQUIRED
```

### Error responses

All errors on `/v1/...` endpoints are `application/json` with this shape:

```text
error           object   REQUIRED
  code          string   REQUIRED
  message       string   REQUIRED
  httpStatus    number   REQUIRED
  requestId     string
  timestamp     string   REQUIRED
  details
```

| Status | Meaning |
|---|---|
| 400 | Invalid request parameters (e.g. a malformed VIN path parameter) |
| 403 | Forbidden: missing required scope, the VIN is not authorized for this caller (`AUTHZ_VIN_UNAUTHORIZED`), or the vehicle is not registered in an eligible EU/EEA market (`AUTHZ_VEHICLE_MARKET_NOT_ELIGIBLE`) |
| 404 | Unknown domain, the domain is served under the other section (telemetry vs. charging), or the vehicle has no data for this domain (`DATA_NOT_AVAILABLE`) |
| 500 | Internal error while fetching vehicle state |
| 503 | Vehicle state provider unavailable |

---

## Authorisation

### `POST /token`

Generate M2M Access Token. Generates an OAuth2 access token using the client credentials grant. Supports both JSON and form-encoded bodies.

Endpoint URL: `https://pc-api.polestar.com/eu-north-1/data-portal/m2m/token`

**Request body**

| Field | Required | Description |
|---|---|---|
| `clientId` | yes | The client ID from your API credential in the Polestar data portal |
| `clientSecret` | yes | The client secret from your API credential in the Polestar data portal |
| `scope` | no | Optional space-separated OAuth scopes to request for this token |

Supported scopes:

- `pdp-telemetry/availability`
- `pdp-telemetry/battery`
- `pdp-telemetry/exterior`
- `pdp-telemetry/health`
- `pdp-telemetry/location`
- `pdp-telemetry/odometer`
- `pdp-telemetry/parkingClimatization`
- `pdp-telemetry/preCleaning`
- `pdp-charging/ampLimit`
- `pdp-charging/chargeLocations`
- `pdp-charging/globalChargeTimer`
- `pdp-charging/isAtChargeLocation`
- `pdp-charging/overrideChargeTimer`
- `pdp-charging/parkingClimateTimer`
- `pdp-charging/targetSoc`

**Responses**

`200` Successfully generated token:

| Field | Type | Required |
|---|---|---|
| `accessToken` | string | yes |
| `expiresIn` | number | yes |
| `tokenType` | string | yes |

Errors (note: different shape than the `/v1` errors):

```text
error              string  REQUIRED
error_description  string  REQUIRED
requestId          string
timestamp          string  REQUIRED
```

| Status | Meaning |
|---|---|
| 400 | Invalid token request |
| 401 | Invalid client credentials |
| 500 | Internal server error while resolving token configuration |
| 502 | Invalid response from identity provider |
| 503 | Identity provider unavailable |

---

## Vehicles

### `GET /v1/vehicles`

Discover available vehicles: lists the VINs the authenticated caller is authorized to access.

Only vehicles registered in an eligible EU/EEA market are listed. The market is re-checked on every request, so a vehicle that moves to a market outside the EU/EEA disappears from this list. A vehicle whose market cannot be checked at the moment is left out too; 503 is only returned when no vehicle can be checked.

**Headers**

| Header | Required | Description |
|---|---|---|
| `x-client-id` | yes | Your own user or account ID (as stored in your credential binding). |
| `x-delegated-account-id` | no | Third-party credentials only. The account (email) whose shared VINs you want to access. The account must belong to the same company domain as the credential. When omitted, VINs are resolved for the account that created the credential. |

**Responses**

`200` Authorized VINs successfully retrieved:

| Field | Type | Required | Description |
|---|---|---|---|
| `data` | array of string | yes | VINs the caller is authorized to access and that are registered in an eligible EU/EEA market. |
| `meta.count` | number | yes | |

Errors (standard `/v1` error shape):

| Status | Meaning |
|---|---|
| 400 | Invalid request parameters |
| 403 | Forbidden: no VIN authorization binding configured for this caller |
| 503 | Vehicle authorization provider unavailable |

---

## Telemetry

Fetch telemetry details. All endpoints return the [common envelope](#common-response-envelope-vehicle-data-endpoints) and the [standard errors](#error-responses). Only the endpoint-specific `data` fields are listed below.

### `GET /v1/vehicles/{vin}/telemetry/availability`

Availability state (availability status, usage mode). Scope: `pdp-telemetry/availability`.

| Field | Type | Description |
|---|---|---|
| `timestamp` | Timestamp | |
| `availabilityStatus` | string | Reported vehicle availability status. |
| `unavailableReason` | string | Reason returned when the vehicle is not available. |
| `usageMode` | string | Current usage mode reported for the vehicle. |

### `GET /v1/vehicles/{vin}/telemetry/battery`

Battery state (charge level, charging status, range estimates). Scope: `pdp-telemetry/battery`.

| Field | Type | Description |
|---|---|---|
| `timestamp` | Timestamp | |
| `averageEnergyConsumptionKwhPer100Km` | number | |
| `averageEnergyConsumptionKwhPer100KmAutomatic` | number | |
| `averageEnergyConsumptionKwhPer100KmSinceCharge` | number | |
| `batteryChargeLevelPercentage` | number | |
| `chargerConnectionStatus` | string | |
| `chargerPowerStatus` | string | |
| `chargingCurrentAmps` | number | |
| `chargingPowerWatts` | number | |
| `chargingStatus` | string | Deprecated upstream; prefer `chargingStatusV2`. |
| `chargingStatusV2` | string | |
| `chargingType` | string | |
| `chargingVoltageVolts` | number | |
| `dischargeInfo.energyAvailable` | number | |
| `dischargeInfo.energyAvailableIncrease` | number | |
| `dischargeInfo.powerLimit` | number | |
| `energyConsumptionPercentageManual` | EnergySplit | |
| `energyConsumptionPercentageAutomatic` | EnergySplit | |
| `energyConsumptionPercentageSinceCharge` | EnergySplit | |
| `energyConsumptionWhManual` | EnergySplit | |
| `energyConsumptionWhAutomatic` | EnergySplit | |
| `energyConsumptionWhSinceCharge` | EnergySplit | |
| `estimatedChargingTimeToFullMinutes` | number | |
| `estimatedChargingTimeMinutesToTargetDistance` | number | |
| `estimatedChargingTimeMinutesToMinimumSoc` | number | |
| `estimatedDistanceToEmptyKm` | number | |
| `estimatedDistanceToEmptyMiles` | number | |
| `manualPreconditioning.preconditioningStatus` | string | |
| `manualPreconditioning.unavailableReason` | string | |
| `manualPreconditioning.startedAt` | Timestamp | |
| `manualPreconditioning.endingAt` | Timestamp | |
| `totalEnergyConsumptionWh` | number | |
| `totalEnergyConsumptionWhAutomatic` | number | |
| `totalEnergyConsumptionWhSinceCharge` | number | |

`EnergySplit` = object with numeric fields `other`, `driving`, `climate`, `battery`.

### `GET /v1/vehicles/{vin}/telemetry/exterior`

Exterior state (door/lock/window status). Scope: `pdp-telemetry/exterior`.

| Field | Type |
|---|---|
| `timestamp` | Timestamp |
| `centralLock` | string |
| `frontLeftDoor`, `frontRightDoor`, `rearLeftDoor`, `rearRightDoor` | string |
| `frontLeftWindow`, `frontRightWindow`, `rearLeftWindow`, `rearRightWindow` | string |
| `hood` | string |
| `tailgate` | string |
| `tankLid` | string |
| `sunroof` | string |
| `alarm` | string |
| `tailgateLock` | string |

### `GET /v1/vehicles/{vin}/telemetry/health`

Health state (service warnings, trip meters). Scope: `pdp-telemetry/health`.

| Field | Type | Description |
|---|---|---|
| `timestamp` | Timestamp | |
| `engineHoursToService` | number | |
| `daysToService` | number | |
| `distanceToServiceKm` | number | |
| `serviceWarning` | string | |
| `brakeFluidLevelWarning` | string | |
| `engineCoolantLevelWarning` | string | |
| `oilLevelWarning` | string | |
| `washerFluidLevelWarning` | string | |
| `frontLeftTyrePressureWarning`, `frontRightTyrePressureWarning`, `rearLeftTyrePressureWarning`, `rearRightTyrePressureWarning` | string | |
| `frontLeftTyrePressureKpa`, `frontRightTyrePressureKpa`, `rearLeftTyrePressureKpa`, `rearRightTyrePressureKpa` | number | |
| `frontTyresReferencePressureKpa` | number | Recommended front tyre pressure for this vehicle. |
| `rearTyresReferencePressureKpa` | number | Recommended rear tyre pressure for this vehicle. |
| `lowVoltageBatteryWarning` | string | |
| `lightWarnings` | object | All fields string, see below. |

`lightWarnings` fields (all string):

- Turn indicators: `turnIndicatorFrontLeft`, `turnIndicatorFrontRight`, `turnIndicatorRearLeft`, `turnIndicatorRearRight`, `turnIndicatorLeft`, `turnIndicatorRight`, `turnIndicatorSideLeft`, `turnIndicatorSideRight`
- Low beam: `lowBeamLeft`, `lowBeamRight`, `lowBeamAny`
- High beam: `highBeamLeft`, `highBeamRight`, `highBeamAny`
- Fog lights: `fogLightFront`, `fogLightRear`, `fogLightRearLeft`, `fogLightRearRight`
- Brake lights: `brakeLightLeft`, `brakeLightRight`, `brakeLightCenter`, `brakeLightAny`
- Position lights: `positionLightFrontLeft`, `positionLightFrontRight`, `positionLightRearLeft`, `positionLightRearRight`, `positionLightFront`, `positionLightRear`
- Daytime running lights: `daytimeRunningLightLeft`, `daytimeRunningLightRight`, `daytimeRunningLightAny`
- `registrationPlateLight`
- Side markers: `sideMarkerLightLeft`, `sideMarkerLightRight`, `sideMarkerLightAny`
- Reverse lights: `reverseLightLeft`, `reverseLightRight`, `reverseLightAny`
- Cornering lights: `corneringLightLeft`, `corneringLightRight`

### `GET /v1/vehicles/{vin}/telemetry/location`

Current location coordinates. Scope: `pdp-telemetry/location`.

| Field | Type | Description |
|---|---|---|
| `timestamp` | Timestamp | |
| `altitude` | string | Altitude in metres, reported as a string. |
| `coordinate.latitude` | number | |
| `coordinate.longitude` | number | |
| `heading` | number | Heading in degrees from true north. |
| `speed` | string | Speed in km/h, reported as a string. |

### `GET /v1/vehicles/{vin}/telemetry/odometer`

Odometer readings. Scope: `pdp-telemetry/odometer`.

| Field | Type |
|---|---|
| `timestamp` | Timestamp |
| `odometerMeters` | number |
| `tripMeterManualKm` | number |
| `averageSpeedKmPerHour` | number |
| `tripMeterAutomaticKm` | number |
| `averageSpeedKmPerHourAutomatic` | number |
| `tripMeterSinceChargeKm` | number |
| `averageSpeedKmPerHourSinceCharge` | number |

### `GET /v1/vehicles/{vin}/telemetry/parking-climatization`

Parking climatization state. Scope: `pdp-telemetry/parkingClimatization`.

| Field | Type | Description |
|---|---|---|
| `timestamp` | Timestamp | |
| `runningStatus` | string | |
| `mainClimateRunningStatus` | string | |
| `runtimeLeftMinutes` | number | Deprecated upstream; prefer `startedAt` and `endingAt`. |
| `errors` | array of string | Active parking-climatization errors. |
| `warnings` | array of string | Active parking-climatization warnings. |
| `ventilation` | string | |
| `currentCompartmentTemperatureCelsius` | number | |
| `requestedCompartmentTemperatureCelsius` | number | |
| `requestedFrontLeftSeat`, `requestedFrontRightSeat`, `requestedRearLeftSeat`, `requestedRearRightSeat` | string | |
| `requestedSteeringWheelHeating` | string | |
| `startedAt` | Timestamp | |
| `endingAt` | Timestamp | |
| `startReason` | string | |

### `GET /v1/vehicles/{vin}/telemetry/pre-cleaning`

Cabin pre-cleaning state (air quality, runtime, cycle status). Scope: `pdp-telemetry/preCleaning`.

| Field | Type |
|---|---|
| `timestamp` | Timestamp |
| `lastCycleCompleted` | Timestamp |
| `measurementDate` | Timestamp |
| `startedAt` | Timestamp |
| `endingAt` | Timestamp |
| `runningStatus` | string |
| `startReason` | string |
| `lastCycleValid` | boolean |
| `measuredAirQualityIndex` | number |
| `measuredParticulateMatter25` | number |
| `runtimeLeftMinutes` | number |
| `error` | string |

---

## Charging settings

Fetch charging settings the owner has configured on the vehicle, including climate timers. All endpoints return the [common envelope](#common-response-envelope-vehicle-data-endpoints) (`metaReceivedAt`: "When the backend received this event.") and the [standard errors](#error-responses).

Many settings exist in a confirmed and a `pending...` variant: the pending value has been sent to the vehicle but not yet confirmed by it.

### `GET /v1/vehicles/{vin}/charging/amp-limit`

Current amp limit. Scope: `pdp-charging/ampLimit`. Vehicles: **Polestar 2**.

| Field | Type |
|---|---|
| `id` | string |
| `updatedAt` | string |
| `updatedAtTimestamp` | Timestamp |
| `ampLimit` | AmpLimit |
| `pendingAmpLimit` | AmpLimit |

`AmpLimit`: `ampLimit` (number), `updatedAt` (string), `updatedAtTimestamp` (Timestamp), `source` (string), `id` (string).

### `GET /v1/vehicles/{vin}/charging/charge-locations`

Configured charge locations. Scope: `pdp-charging/chargeLocations`. Vehicles: **Polestar 3**.

| Field | Type | Description |
|---|---|---|
| `id` | string | |
| `chargeLocations` | array of ChargeLocation | |
| `pendingChargeLocations` | array of ChargeLocation | Locations sent to the vehicle that it has not confirmed yet. |
| `pendingDeleteChargeLocations` | array of ChargeLocation | Locations awaiting deletion on the vehicle. |
| `utc0` | boolean | True when the vehicle reports its timer times in UTC rather than local time. |

`ChargeLocation`:

| Field | Type |
|---|---|
| `metadata` | SettingMetadata |
| `locationId` | string |
| `locationAlias` | string |
| `coordinate.latitude` / `coordinate.longitude` | number |
| `ampLimit` | number |
| `minimumSoc` | number |
| `isOptimizedChargingEnabled` | boolean |
| `isBidirectionalChargingEnabled` | boolean |
| `availableOptimizedCharging` | string |
| `chargeTimers[]` | `id` (string), `activated` (boolean), `start` (TimeOfDay), `stop` (TimeOfDay), `activeDays` (array of string) |
| `departureTimes[]` | `id` (string), `activated` (boolean), `departureTime` (TimeOfDay), `activeDays` (array of string) |
| `locationType` | string |

### `GET /v1/vehicles/{vin}/charging/charge-now`

Status of the Charge Now action. Scope: `pdp-charging/overrideChargeTimer`. Vehicles: All.

| Field | Type |
|---|---|
| `id` | string |
| `syncedOverrideChargeTimer` | OverrideChargeTimer |
| `pendingOverrideChargeTimer` | OverrideChargeTimer |

`OverrideChargeTimer`: `override` (boolean, true while the charge timer is overridden, i.e. Charge Now is on), `updatedAt` (string), `updatedAtTimestamp` (Timestamp).

### `GET /v1/vehicles/{vin}/charging/global-charge-timer`

Global charge timer schedules. Scope: `pdp-charging/globalChargeTimer`. Vehicles: **Polestar 2, Polestar 4**.

| Field | Type | Description |
|---|---|---|
| `id` | string | |
| `globalChargeTimer` | GlobalChargeTimer | |
| `pendingGlobalChargeTimer` | GlobalChargeTimer | |
| `utc0` | boolean | True when the vehicle reports its timer times in UTC rather than local time. |

`GlobalChargeTimer`: `start` (TimeOfDay), `stop` (TimeOfDay), `activated` (boolean), `metadata` (SettingMetadata).

### `GET /v1/vehicles/{vin}/charging/is-at-charge-location`

Whether the vehicle is parked at one of its saved charge locations, and since when. Scope: `pdp-charging/isAtChargeLocation`. Vehicles: **Polestar 3**.

| Field | Type | Description |
|---|---|---|
| `id` | string | |
| `locationId` | string | The charge location the vehicle is currently at. |
| `arrivedAt` | string | When the vehicle arrived at the location. |
| `arrivedAtTimestamp` | Timestamp | |

### `GET /v1/vehicles/{vin}/charging/parking-climate-timer`

Parking climate timers and their settings. Scope: `pdp-charging/parkingClimateTimer`. Vehicles: All.

| Field | Type | Description |
|---|---|---|
| `id` | string | |
| `updatedAt` | string | |
| `updatedAtTimestamp` | Timestamp | |
| `parkingClimateTimers` | array of ParkingClimateTimer | |
| `pendingParkingClimateTimers` | array of ParkingClimateTimer | Timers sent to the vehicle that it has not confirmed yet. |
| `pendingDeleteParkingClimateTimers` | array of ParkingClimateTimer | Timers awaiting deletion on the vehicle. |
| `timerSettings` | TimerSettings | |
| `pendingTimerSettings` | TimerSettings | |
| `utc0` | boolean | True when the vehicle reports its timer times in UTC rather than local time. |

`ParkingClimateTimer`:

| Field | Type | Description |
|---|---|---|
| `timerId` | string | |
| `index` | number | |
| `readyAt` | TimeOfDay | |
| `activated` | boolean | |
| `repeat` | boolean | True when the timer repeats weekly on the listed weekdays. |
| `weekdays` | array of string | |
| `startDate` | object | `year`, `month`, `day` (number) |
| `metadata` | SettingMetadata | |

`TimerSettings`:

| Field | Type |
|---|---|
| `seatHeatingIntensity.frontRowLeftSeat`, `.frontRowRightSeat`, `.rearRowLeftSeat`, `.rearRowRightSeat` | string |
| `steeringWheelHeatingIntensity` | string |
| `requestedCompartmentTemperatureCelsius` | number |
| `isCompartmentTemperatureRequested` | boolean |
| `batteryPreconditioning` | string |

### `GET /v1/vehicles/{vin}/charging/target-soc`

Target state of charge (SoC). Scope: `pdp-charging/targetSoc`. Vehicles: All.

| Field | Type |
|---|---|
| `id` | string |
| `updatedAt` | string |
| `timestamp` | Timestamp |
| `targetSoc` | TargetSoc |
| `pendingTargetSoc` | TargetSoc |

`TargetSoc`: `batteryChargeTargetLevel` (number), `timestamp` (Timestamp), `chargeTargetLevelSettingType` (string), `updatedAt` (string), `source` (string), `id` (string).
