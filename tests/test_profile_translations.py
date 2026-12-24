import json
from pathlib import Path


ROOT = Path(__file__).parents[1] / "custom_components" / "ev_charge_tracker"


def test_profile_sensor_labels_and_descriptions_are_localized():
    strings = json.loads((ROOT / "strings.json").read_text(encoding="utf-8"))
    english = json.loads((ROOT / "translations" / "en.json").read_text(encoding="utf-8"))
    spanish = json.loads((ROOT / "translations" / "es.json").read_text(encoding="utf-8"))

    profile = strings["options"]["step"]["profile"]
    en_profile = english["options"]["step"]["profile"]
    es_profile = spanish["options"]["step"]["profile"]

    for key in ("odometer_entity", "consumption_total_energy", "consumption_six_week_average"):
        assert key in profile["data"]
        assert key in profile["data_description"]
        assert key in en_profile["data"]
        assert key in en_profile["data_description"]
        assert key in es_profile["data"]
        assert key in es_profile["data_description"]

    assert profile["data"]["odometer_entity"] == "Odómetro"
    assert "opcional" not in profile["data"]["odometer_entity"].lower()
    assert "optional" not in en_profile["data"]["odometer_entity"].lower()
    assert "opcional" in profile["data"]["consumption_six_week_average"].lower()
    assert "optional" in en_profile["data"]["consumption_six_week_average"].lower()

    assert "gráfica" in es_profile["data_description"]["consumption_total_energy"].lower()
    assert "chart" in en_profile["data_description"]["consumption_total_energy"].lower()
    assert "opcional" in es_profile["data_description"]["consumption_six_week_average"].lower()
    assert "optional" in en_profile["data_description"]["consumption_six_week_average"].lower()



def test_public_ac_dc_cable_fields_use_binary_sensor_selectors_and_labels():
    config_flow = (ROOT / "config_flow.py").read_text(encoding="utf-8")
    strings = json.loads((ROOT / "strings.json").read_text(encoding="utf-8"))
    english = json.loads((ROOT / "translations" / "en.json").read_text(encoding="utf-8"))
    spanish = json.loads((ROOT / "translations" / "es.json").read_text(encoding="utf-8"))

    assert 'selector.EntitySelectorConfig(filter=[{"domain": domain}])' in config_flow

    for key in ("public_ac_cable_entity", "public_dc_cable_entity"):
        assert f'optional_entity(CONF_PUBLIC_{("AC" if "ac_" in key else "DC")}_CABLE_ENTITY, "binary_sensor")' in config_flow
        assert "binary_sensor" in strings["options"]["step"]["public_sensors"]["data"][key]
        assert "binary_sensor" in english["options"]["step"]["public_sensors"]["data"][key]
        assert "binary_sensor" in spanish["options"]["step"]["public_sensors"]["data"][key]
