from custom_components.ev_charge_tracker.charging_classification import (
    classify_charging_type,
    normalize_connection_state,
    classify_environment,
)


def test_public_signature_takes_precedence_over_broad_domestic_or_rule():
    assert classify_environment(
        domestic_charging=False,
        vehicle_charging=True,
        domestic_cable_connected=False,
        vehicle_cable_connected=True,
    ) == "public"


def test_domestic_when_v2c_and_vehicle_signals_confirm_connection_and_charge():
    assert classify_environment(
        domestic_charging=True,
        vehicle_charging=False,
        domestic_cable_connected=True,
        vehicle_cable_connected=False,
    ) == "domestic"


def test_domestic_when_vehicle_reports_charging_but_v2c_cable_is_connected():
    assert classify_environment(
        domestic_charging=False,
        vehicle_charging=True,
        domestic_cable_connected=True,
        vehicle_cable_connected=True,
    ) == "domestic"


def test_no_activity_is_unknown():
    assert classify_environment(
        domestic_charging=False,
        vehicle_charging=False,
        domestic_cable_connected=False,
        vehicle_cable_connected=False,
    ) == "unknown"


def test_missing_or_unavailable_signals_are_not_treated_as_false():
    assert classify_environment(
        domestic_charging=None,
        vehicle_charging=True,
        domestic_cable_connected=None,
        vehicle_cable_connected=True,
    ) == "unknown"


def test_ac_and_dc_are_detected_from_vehicle_cable_signals():
    assert classify_charging_type(ac_cable_connected=True, dc_cable_connected=False) == "ac"
    assert classify_charging_type(ac_cable_connected=False, dc_cable_connected=True) == "dc"


def test_missing_dc_signal_is_not_treated_as_ac():
    assert classify_charging_type(ac_cable_connected=None, dc_cable_connected=False) == "unknown"
    assert classify_charging_type(ac_cable_connected=True, dc_cable_connected=None) == "unknown"

 

def test_normalize_connection_sensor_states_in_spanish_and_english():
    assert normalize_connection_state("Conectado") is True
    assert normalize_connection_state("Desenchufado") is False
    assert normalize_connection_state("connected") is True
    assert normalize_connection_state("unplugged") is False


def test_unrecognized_connection_sensor_states_remain_unknown():
    assert normalize_connection_state("Conectando") is None
    assert normalize_connection_state("unknown") is None
    assert normalize_connection_state(None) is None



def test_dedicated_dc_takes_priority_over_general_cable():
    assert classify_charging_type(
        ac_cable_connected=True, dc_cable_connected=True
    ) == "dc"
    assert classify_charging_type(ac_cable_connected=None, dc_cable_connected=True) == "dc"


def test_ac_dc_neither_connected_is_unknown():
    assert classify_charging_type(
        ac_cable_connected=False, dc_cable_connected=False
    ) == "unknown"


def test_ac_dc_unknown_and_false_is_unknown():
    assert classify_charging_type(
        ac_cable_connected=None, dc_cable_connected=False
    ) == "unknown"
    assert classify_charging_type(
        ac_cable_connected=True, dc_cable_connected=None
    ) == "unknown"


def test_normalized_unavailable_and_transition_states_remain_unknown():
    assert normalize_connection_state("unavailable") is None
    assert normalize_connection_state("No disponible") is None
    assert normalize_connection_state("Conectando") is None
