#!/usr/bin/env python3
"""Simple round-robin load balancer VNF.

Receives HTTP requests and forwards each one to the next backend.
"""

from __future__ import annotations

import itertools
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, request
import requests

app = Flask(__name__)

LISTEN_PORT = int(os.getenv("LISTEN_PORT", "8081"))
BACKENDS = [b.strip() for b in os.getenv("BACKENDS", "http://10.0.0.2:8000,http://10.0.0.30:9000").split(",") if b.strip()]
backend_cycle = itertools.cycle(BACKENDS)
LOG_FILE = Path(os.getenv("LB_LOG", "/logs/lb_events.jsonl"))
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)


def write_log(event: str, payload: dict):
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "payload": payload,
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "backends": BACKENDS})


@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def route(path):
    target = next(backend_cycle)
    target_url = f"{target.rstrip('/')}/{path}"

    headers = {k: v for k, v in request.headers.items() if k.lower() != "host"}

    try:
        resp = requests.request(
            method=request.method,
            url=target_url,
            headers=headers,
            data=request.get_data(),
            timeout=3,
        )
    except requests.RequestException as exc:
        write_log("backend_error", {"backend": target, "error": str(exc)})
        return jsonify({"status": "error", "backend": target, "message": "backend unavailable"}), 502

    write_log("forwarded", {"backend": target, "path": path, "status": resp.status_code})

    excluded_headers = {"content-encoding", "content-length", "transfer-encoding", "connection"}
    response_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in excluded_headers]
    return Response(resp.content, resp.status_code, response_headers)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=LISTEN_PORT)
