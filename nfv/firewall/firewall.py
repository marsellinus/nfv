#!/usr/bin/env python3
"""Simple firewall VNF.

Acts as an HTTP proxy that can block requests by source IP or destination port.
Useful for SDN/NFV chaining demos and logging blocked traffic.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, request
import requests

app = Flask(__name__)

LISTEN_PORT = int(os.getenv("LISTEN_PORT", "8080"))
FORWARD_TARGET = os.getenv("FORWARD_TARGET", "http://10.0.0.20:8081")
BLOCKED_IPS = {ip.strip() for ip in os.getenv("BLOCKED_IPS", "10.0.0.3").split(",") if ip.strip()}
BLOCKED_PORTS = {int(p.strip()) for p in os.getenv("BLOCKED_PORTS", "23,445").split(",") if p.strip()}
LOG_FILE = Path(os.getenv("FIREWALL_LOG", "/logs/firewall_events.jsonl"))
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
    return jsonify({"status": "ok", "blocked_ips": sorted(BLOCKED_IPS), "blocked_ports": sorted(BLOCKED_PORTS)})


@app.route("/admin/policy", methods=["GET"])
def admin_policy():
    return jsonify({"blocked_ips": sorted(BLOCKED_IPS), "blocked_ports": sorted(BLOCKED_PORTS)})


@app.route("/admin/block_ip", methods=["POST"])
def admin_block_ip():
    payload = request.get_json(silent=True) or {}
    ip = str(payload.get("ip", "")).strip()
    if not ip:
        return jsonify({"ok": False, "error": "ip is required"}), 400

    BLOCKED_IPS.add(ip)
    write_log("policy_block_ip", {"ip": ip})
    return jsonify({"ok": True, "blocked_ips": sorted(BLOCKED_IPS)})


@app.route("/admin/unblock_ip", methods=["POST"])
def admin_unblock_ip():
    payload = request.get_json(silent=True) or {}
    ip = str(payload.get("ip", "")).strip()
    if not ip:
        return jsonify({"ok": False, "error": "ip is required"}), 400

    BLOCKED_IPS.discard(ip)
    write_log("policy_unblock_ip", {"ip": ip})
    return jsonify({"ok": True, "blocked_ips": sorted(BLOCKED_IPS)})


@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def proxy(path):
    src_ip = request.headers.get("X-Client-IP", request.remote_addr)
    dst_port = int(request.headers.get("X-Dst-Port", LISTEN_PORT))

    if src_ip in BLOCKED_IPS or dst_port in BLOCKED_PORTS:
        write_log("blocked", {"src_ip": src_ip, "dst_port": dst_port, "path": path})
        return jsonify({"status": "blocked", "src_ip": src_ip, "dst_port": dst_port}), 403

    url = f"{FORWARD_TARGET.rstrip('/')}/{path}"
    headers = {k: v for k, v in request.headers.items() if k.lower() != "host"}

    try:
        resp = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            timeout=3,
        )
    except requests.RequestException as exc:
        write_log("forward_error", {"error": str(exc), "target": url})
        return jsonify({"status": "error", "message": "upstream unavailable"}), 502

    write_log("allowed", {"src_ip": src_ip, "path": path, "status": resp.status_code})

    excluded_headers = {"content-encoding", "content-length", "transfer-encoding", "connection"}
    response_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in excluded_headers]
    return Response(resp.content, resp.status_code, response_headers)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=LISTEN_PORT)
