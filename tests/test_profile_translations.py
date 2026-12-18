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
