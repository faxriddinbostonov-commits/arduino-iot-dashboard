import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import requests
from bs4 import BeautifulSoup


# Configuration

OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = "nomic-embed-text"
CODING_MODEL = "ollama_chat/qwen2.5-coder:3b"

DATABASE = Path("knowledge.json")
CONTEXT = Path("rag_context.md")

CHUNK_SIZE = 1200
TOP_K = 4
MAX_ATTEMPTS = 3

MQTT_BROKER = "192.168.232.253"
MQTT_PORT = 1883
MQTT_TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

APP_FILES = [
    "app.py",
    "mqtt_service.py",
    "templates/index.html",
]
TEST_FILE = "test_app.py"
ALL_TRACKED_FILES = APP_FILES + [
    TEST_FILE,
    "requirements.txt",
    "Dockerfile",
    "Jenkinsfile",
]

DEFAULT_TASK = (
    "Build a real-time Flask IoT monitoring dashboard that connects to the MQTT "
    f"broker at {MQTT_BROKER}:{MQTT_PORT}, subscribes to {', '.join(MQTT_TOPICS)}, "
    "safely parses JSON sensor payloads with thread locking, handles malformed data "
    "and broker disconnects gracefully, exposes /api/data as JSON, and updates "
    "templates/index.html automatically without page reloads."
)

DOCUMENTATION = [
    "https://docs.python.org/3.12/tutorial/controlflow.html",
    "https://docs.python.org/3.12/tutorial/datastructures.html",
    "https://docs.python.org/3.12/tutorial/errors.html",
    "https://docs.python.org/3.12/library/json.html",
    "https://docs.python.org/3.12/library/threading.html",
    "https://flask.palletsprojects.com/en/stable/quickstart/",
    "https://flask.palletsprojects.com/en/stable/testing/",
    "https://docs.pytest.org/en/stable/how-to/assert.html",
    "https://docs.pytest.org/en/stable/how-to/fixtures.html",
]

IOT_DOCS = [
    (
        "local://paho-mqtt-python",
        """# MQTT Communication in Python (paho-mqtt v2)
        Use `mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)`. Configure automatic
        reconnection with `client.reconnect_delay_set(min_delay=1, max_delay=30)`.
        Use `client.connect_async(host, port, keepalive=60)` followed by
        `client.loop_start()` so Flask starts even if the broker is unreachable.
        Track connection status (`connected = True/False`) inside `on_connect`
        and `on_disconnect` callbacks.""",
    ),
    (
        "local://flask-iot-dashboard",
        """# Flask Web Application Development & JSON API
        Create a Flask app with `@app.route('/')` rendering `templates/index.html`
        and `@app.route('/api/data')` returning `jsonify({'connected': bool, 'sensors': dict})`.
        Keep MQTT message parsing and state storage in `mqtt_service.py` as pure,
        testable functions separate from Flask HTTP routes.""",
    ),
    (
        "local://json-data-processing",
        """# JSON Data Processing & Validation
        Decode `msg.payload.decode('utf-8')` inside a
        `try...except (UnicodeDecodeError, json.JSONDecodeError)` block. Validate
        that the parsed JSON is a dictionary (`isinstance(data, dict)`) and that
        `msg.topic` is in the supported topics list. Ignore malformed payloads or
        unsupported topics without raising unhandled exceptions.""",
    ),
    (
        "local://thread-safety",
        """# Concurrent Execution & Thread Safety
        Because `paho-mqtt` invokes `on_connect`, `on_disconnect`, and `on_message`
        on a background network thread while Flask serves requests on worker threads,
        protect shared sensor dictionaries and connection flags with `threading.Lock()`
        (`with state_lock:`). Return deep copies from getter functions.""",
    ),
    (
        "local://realtime-web-visualization",
        """# Real-Time Web-Based Data Visualization
        In `templates/index.html`, poll `/api/data` every 1000 ms using `fetch('/api/data')`
        inside `setInterval`. Update sensor values, timestamps, and the MQTT connection
        status badge dynamically via DOM properties (`textContent`, `className`) without
        reloading the page.""",
    ),
    (
        "local://pytest-automated-testing",
        """# Automated Software Testing with pytest
        Test MQTT payload processing, invalid JSON handling, unsupported topics, and
        thread-safe state retrieval by calling `process_message(topic, payload_bytes)`
        directly without a live MQTT broker or Arduino. Use `app.test_client()` to
        verify HTTP 200 on `/` and valid JSON structure on `/api/data`.""",
    ),
]

os.chdir(Path(__file__).resolve().parent)
os.environ["OLLAMA_API_BASE"] = OLLAMA_URL


# Generate embeddings using Ollama

def embed(texts):
    response = requests.post(
        OLLAMA_URL + "/api/embed",
        json={"model": EMBED_MODEL, "input": texts},
        timeout=300,
        )
    response.raise_for_status()
    return response.json()["embeddings"]


# Download and index documentation

def build_knowledge():
    records = []

    for source, raw_text in IOT_DOCS:
        cleaned = textwrap.dedent(raw_text).strip()
        vector = embed(["search_document: " + cleaned])[0]
        records.append({
            "source": source,
            "text": cleaned,
            "embedding": vector,
        })

    for url in DOCUMENTATION:
        print("Downloading:", url)
        response = requests.get(url, timeout=60)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup.select("script, style, nav, header, footer"):
            tag.decompose()

        main = soup.find("main") or soup.body
        text = main.get_text(" ", strip=True)

        chunks = [
            text[i:i + CHUNK_SIZE]
            for i in range(0, len(text), CHUNK_SIZE - 200)
        ]

        for start in range(0, len(chunks), 16):
            batch = chunks[start:start + 16]
            vectors = embed(["search_document: " + chunk for chunk in batch])
            for chunk, vector in zip(batch, vectors):
                records.append({
                    "source": url,
                    "text": chunk,
                    "embedding": vector,
                })

    DATABASE.write_text(json.dumps(records), encoding="utf-8")
    print("Indexed chunks:", len(records))


# Retrieve relevant documentation

def retrieve(task):
    records = json.loads(DATABASE.read_text(encoding="utf-8"))
    query = np.array(embed(["search_query: " + task])[0])
    vectors = np.array([record["embedding"] for record in records])

    scores = (vectors @ query) / (
            np.linalg.norm(vectors, axis=1) * np.linalg.norm(query) + 1e-12
    )
    indexes = np.argsort(scores)[-TOP_K:][::-1]

    sections = ["# Retrieved Technical Documentation"]
    for index in indexes:
        record = records[index]
        print(f"Retrieved ({scores[index]:.3f}): {record['source']}")
        sections.append(f"Source: {record['source']}\n\n{record['text']}")

    CONTEXT.write_text("\n\n---\n\n".join(sections), encoding="utf-8")


# Execute a shell command

def run(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace",
    )
    output = result.stdout + result.stderr
    if output.strip():
        print(output)
    return result.returncode, output


# Validate generated code

def test_project():
    py_files = [f for f in APP_FILES if f.endswith(".py")] + [TEST_FILE]
    code, output = run([sys.executable, "-m", "py_compile", *py_files])
    if code != 0:
        return code, output

    code, output = run([sys.executable, "-m", "pytest", "-q"])
    if code != 0:
        return code, output

    return run([
        sys.executable,
        "-c",
        "from app import app; "
        "c = app.test_client(); "
        "assert c.get('/').status_code == 200; "
        "assert c.get('/api/data').status_code == 200",
    ])


# Invoke Aider

def generate_code(task):
    return subprocess.run([
        "aider",
        "--model", CODING_MODEL,
        "--edit-format", "whole",
        "--map-tokens", "0",
        "--no-analytics",
        "--no-auto-commits",
        "--no-dirty-commits",
        "--yes-always",
        "--read", str(CONTEXT),
        "--read", TEST_FILE,
        "--message", task,
        *APP_FILES,
    ]).returncode


# Main agent workflow

def main():
    if "--index" in sys.argv:
        build_knowledge()
        return

    if "--test-rag" in sys.argv:
        if not DATABASE.exists():
            build_knowledge()
        retrieve("MQTT paho thread safety Flask JSON API pytest")
        print("\nSaved context to", CONTEXT)
        return

    code, status = run(["git", "status", "--porcelain"])
    if code != 0 or status.strip():
        print("Start with a clean Git working tree.")
        return

    if not DATABASE.exists():
        build_knowledge()

    print("\nChecking existing project...")
    code, output = test_project()
    if code != 0:
        print("Fix existing errors before starting.")
        return

    task = input("\nEnter development task (Enter for default IoT prompt): ").strip()
    if not task:
        task = DEFAULT_TASK

    print("\nRetrieving documentation...")
    retrieve(task)

    prompt = (
        f"{task}\n"
        f"MQTT Broker: {MQTT_BROKER}:{MQTT_PORT}\n"
        f"Topics: {', '.join(MQTT_TOPICS)}\n"
        "Use the retrieved documentation as reference.\n"
        "Preserve existing functionality.\n"
        "Do not modify the existing tests."
    )

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\nAttempt {attempt}/{MAX_ATTEMPTS}")
        code = generate_code(prompt)
        if code != 0:
            print("Aider execution failed.")
            return

        code, output = test_project()
        if code == 0:
            print("\nAll automated checks passed.")
            break

        prompt = (
            f"{task}\n"
            f"Correct the following errors:\n{output[-4000:]}\n"
            "Do not modify the existing tests."
        )
    else:
        print("Maximum correction attempts reached.")
        print("Changes were not pushed to GitHub.")
        return

    run(["git", "diff", "--", *APP_FILES])

    code, changes = run(["git", "status", "--porcelain"])
    if code != 0 or not changes.strip():
        print("No changes to publish.")
        return

    answer = input("\nCommit and push changes to GitHub? (y/n): ")
    if answer.lower() != "y":
        print("Changes remain local.")
        return

    commands = [
        ["git", "add", *APP_FILES],
        ["git", "commit", "-m", "RAG agent: " + task[:60]],
        ["git", "push", "origin", "main"],
    ]
    for command in commands:
        code, output = run(command)
        if code != 0:
            print("Git operation failed.")
            return

    print("Code pushed successfully.")
    print("Jenkins will detect the repository update.")


if __name__ == "__main__":
    main()
