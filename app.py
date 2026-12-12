from flask import Flask, jsonify, render_template
from mqtt_service import get_state, start_mqtt

app = Flask(__name__)
start_mqtt()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/data")
def api_data():
    return jsonify(get_state())


@app.route("/health")
def health_check():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
