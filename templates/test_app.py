import os
os.environ["TESTING"] = "1"

import pytest
from app import app
from mqtt_service import get_state, process_message, reset_state, set_connected


@pytest.fixture(autouse=True)
def clean_state():
    reset_state()
    yield
    reset_state()


def test_valid_mqtt_payload_processing():
    assert process_message("arduino/thermo", b'{"temperature": 24.5, "humidity": 40.1}') is True
    assert process_message("arduino/distance", b'{"distance_mm": 150.0}') is True
    assert process_message("arduino/knob", b'{"value": 5, "pressed": true}') is True
    assert process_message("arduino/buttons", b'{"A": true, "B": false, "C": true}') is True
    assert process_message(
        "arduino/movement",
        b'{"x": 0.01, "y": 0.02, "z": 1.0, "roll": 0.5, "pitch": 0.3, "yaw": 0.0}',
    ) is True

    state = get_state()
    assert state["sensors"]["arduino/thermo"]["temperature"] == 24.5
    assert state["sensors"]["arduino/distance"]["distance_mm"] == 150.0
    assert state["sensors"]["arduino/knob"]["pressed"] is True
    assert state["sensors"]["arduino/buttons"]["A"] is True
    assert state["sensors"]["arduino/movement"]["z"] == 1.0


def test_invalid_messages_handled_safely():
    process_message("arduino/thermo", b'{"temperature": 22.0, "humidity": 35.0}')

    assert process_message("arduino/thermo", b"not-valid-json") is False
    assert process_message("arduino/thermo", b"\xff\xfe\xfd") is False
    assert process_message("arduino/thermo", b"[1, 2, 3]") is False

    state = get_state()
    assert state["sensors"]["arduino/thermo"]["temperature"] == 22.0


def test_unsupported_topics_ignored():
    assert process_message("arduino/unknown", b'{"value": 123}') is False
    assert process_message("other/topic", b'{"a": 1}') is False

    state = get_state()
    assert "arduino/unknown" not in state["sensors"]


def test_flask_dashboard_and_json_api():
    client = app.test_client()

    home_res = client.get("/")
    assert home_res.status_code == 200
    assert b"Arduino IoT Dashboard" in home_res.data

    empty_api = client.get("/api/data")
    assert empty_api.status_code == 200
    data = empty_api.get_json()
    assert data["connected"] is False
    assert data["sensors"]["arduino/thermo"] is None

    set_connected(True)
    process_message("arduino/distance", b'{"distance_mm": 276.0}')

    live_api = client.get("/api/data")
    live_data = live_api.get_json()
    assert live_data["connected"] is True
    assert live_data["sensors"]["arduino/distance"]["distance_mm"] == 276.0
