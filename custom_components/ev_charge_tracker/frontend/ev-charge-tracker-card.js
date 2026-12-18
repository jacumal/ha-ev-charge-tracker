/* ChargeTrack Lovelace card
 * Copyright (c) ChargeTrack contributors. MIT.
 */
const CARD_VERSION = "0.2.18";
// Share historical statistics between card instances so duplicated dashboards do not multiply Recorder queries.
const CHARGETRACK_CONSUMPTION_HISTORY_SHARED = new WeakMap();
const CHARGETRACK_CONSUMPTION_HISTORY_TTL = 1800000;
const CHARGETRACK_CONSUMPTION_MIN_DISTANCE_KM = 20;