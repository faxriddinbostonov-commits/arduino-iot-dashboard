import copy
import json
import os
import threading
import time
import paho.mqtt.client as mqtt

MQTT_BROKER = os.getenv("MQTT_BROKER", "192.168.232.253")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

MAX_HISTORY = 60

state_lock = threading.Lock()
_connected = False
_sensors = {topic: None for topic in TOPICS}
_last_updated = {topic: None for topic in TOPICS}
_temp_history = []
_client = None


def reset_state():
    global _connected, _sensors, _last_updated, _temp_history
    with state_lock:
        _connected = False
        _sensors = {topic: None for topic in TOPICS}
        _last_updated = {topic: None for topic in TOPICS}
        _temp_history = []


def set_connected(status: bool):
    global _connected
    with state_lock:
        _connected = bool(status)


def process_message(topic: str, payload) -> bool:
    if topic not in TOPICS:
        return False

    try:
        if isinstance(payload, bytes):
            raw = payload.decode("utf-8")
        elif isinstance(payload, str):
            raw = payload
        else:
            return False

        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False

    if not isinstance(data, dict):
        return False

    now_str = time.strftime("%H:%M:%S")
    with state_lock:
        _sensors[topic] = data
        _last_updated[topic] = now_str
        if topic == "arduino/thermo" and isinstance(data.get("temperature"), (int, float)):
            _temp_history.append({
                "time": now_str,
                "temperature": float(data["temperature"]),
            })
            if len(_temp_history) > MAX_HISTORY:
                _temp_history.pop(0)

    return True


def get_state() -> dict:
    with state_lock:
        return {
            "connected": _connected,
            "broker": f"{MQTT_BROKER}:{MQTT_PORT}",
            "sensors": copy.deepcopy(_sensors),
            "last_updated": copy.deepcopy(_last_updated),
            "history": copy.deepcopy(_temp_history),
        }


def _on_connect(client, userdata, flags, reason_code, properties=None):
    is_ok = (reason_code == 0) if isinstance(reason_code, int) else (not reason_code.is_failure)
    set_connected(is_ok)
    if is_ok:
        client.subscribe([(t, 0) for t in TOPICS])


def _on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    set_connected(False)


def _on_message(client, userdata, msg):
    process_message(msg.topic, msg.payload)


def start_mqtt():
    global _client
    if _client is not None or os.getenv("TESTING") == "1":
        return

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.on_connect = _on_connect
    client.on_disconnect = _on_disconnect
    client.on_message = _on_message

    try:
        client.connect_async(MQTT_BROKER, MQTT_PORT, keepalive=60)
        client.loop_start()
        _client = client
    except Exception:
        set_connected(False)