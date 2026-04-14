#!/usr/bin/env python3
"""Minimal honeypot VNF for suspicious traffic redirection demo."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request

app = Flask(__name__)
LOG_FILE = Path(os.getenv("HONEYPOT_LOG", "/logs/honeypot_events.jsonl"))
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)


def write_log(event: str, payload: dict):
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "payload": payload,
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def catch_all(path):
    payload = {
        "method": request.method,
        "path": path,
        "src_ip": request.remote_addr,
        "headers": dict(request.headers),
    }
    write_log("captured", payload)
    return jsonify({"status": "captured", "message": "request logged by honeypot"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=9000)
