#!/usr/bin/env python3
"""Web control center for NFV + SDN demo environment.

Provides:
- Service status (VNFs, Ryu controller)
- Runtime controls (start/stop VNFs and controller)
- Log inspection for JSONL event streams
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from flask import Flask, jsonify, render_template, request

APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
LOG_DIR = ROOT_DIR / "logs"

ALLOWED_LOGS = {
    "controller": LOG_DIR / "controller_events.jsonl",
    "firewall": LOG_DIR / "firewall_events.jsonl",
    "lb": LOG_DIR / "lb_events.jsonl",
    "honeypot": LOG_DIR / "honeypot_events.jsonl",
    "ryu": LOG_DIR / "ryu.log",
}

COMPOSE_SERVICES = ["fw-vnf", "lb-vnf", "honeypot-vnf"]
POLICY_FILE = LOG_DIR / "access_policy.json"

KNOWN_USERS = [
    {"id": "h1", "name": "Client h1", "ip": "10.0.0.1"},
    {"id": "h2", "name": "Server h2", "ip": "10.0.0.2"},
    {"id": "h3", "name": "Attacker h3", "ip": "10.0.0.3"},
]

IP_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")

app = Flask(__name__, template_folder="templates", static_folder="static")

SIM_VNF: Dict[str, Any] = {
    "name": "sim-firewall-vnf",
    "running": False,
    "mode": "idle",
    "traffic_pps": 0,
    "allowed": 0,
    "blocked": 0,
    "updated_at": None,
}


def _load_policy() -> Dict[str, Any]:
    if not POLICY_FILE.exists():
        return {"ryu_denied_ips": [], "vnf_blocked_ips": []}
    try:
        data = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"ryu_denied_ips": [], "vnf_blocked_ips": []}

    return {
        "ryu_denied_ips": list(data.get("ryu_denied_ips", [])),
        "vnf_blocked_ips": list(data.get("vnf_blocked_ips", [])),
    }


def _save_policy(policy: Dict[str, Any]):
    POLICY_FILE.parent.mkdir(parents=True, exist_ok=True)
    POLICY_FILE.write_text(json.dumps(policy, indent=2), encoding="utf-8")


def _run(cmd: str, timeout: int = 25) -> Tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT_DIR),
        shell=True,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def _compose_ps() -> Dict[str, Dict[str, Any]]:
    status: Dict[str, Dict[str, Any]] = {name: {"state": "not_found", "healthy": False} for name in COMPOSE_SERVICES}
    code, out, err = _run("docker compose ps --format json", timeout=20)
    if code != 0:
        return {
            **status,
            "_meta": {"error": err or "docker compose unavailable"},
        }

    entries: List[Dict[str, Any]] = []
    raw = out.strip()
    if raw.startswith("["):
        try:
            entries = json.loads(raw)
        except json.JSONDecodeError:
            entries = []
    else:
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    for row in entries:
        name = row.get("Name")
        state = row.get("State", "unknown")
        health = row.get("Health", "")
        if name in status:
            status[name] = {
                "state": state,
                "healthy": str(health).lower() in {"healthy", "running", ""} and state.lower() == "running",
            }

    return status


def _controller_status() -> Dict[str, Any]:
    code, out, _ = _run("docker inspect -f '{{.State.Running}}' ryu-controller 2>/dev/null")
    if code == 0 and out.strip() == "true":
        return {"mode": "docker", "running": True}

    code, out, _ = _run(r"pgrep -af 'ryu\.cmd\.manager|ryu-manager.*controller/ryu_app\.py'")
    return {
        "mode": "local",
        "running": code == 0 and bool(out.strip()),
        "process": out.splitlines() if out else [],
    }


def _tail_file(path: Path, limit: int) -> List[str]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()
    return [line.rstrip("\n") for line in lines[-limit:]]


def _parse_jsonl(path: Path, limit: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for line in _tail_file(path, limit):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            rows.append({"raw": line, "event": "malformed"})
    return rows


def _event_summary() -> Dict[str, Any]:
    summary: Dict[str, Any] = {}
    for key, path in ALLOWED_LOGS.items():
        if key == "ryu":
            continue
        items = _parse_jsonl(path, 250)
        event_counts: Dict[str, int] = {}
        for item in items:
            ev = item.get("event", "unknown")
            event_counts[ev] = event_counts.get(ev, 0) + 1
        summary[key] = {
            "total_recent": len(items),
            "event_counts": event_counts,
            "last_event": items[len(items) - 1] if items else None,
        }
    return summary


def _safe_shell(command: str) -> Dict[str, Any]:
    try:
        code, out, err = _run(command, timeout=120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "command timeout", "command": command}

    return {
        "ok": code == 0,
        "code": code,
        "stdout": out,
        "stderr": err,
        "command": command,
    }


def _validate_ip(ip: str) -> bool:
    if not IP_RE.match(ip):
        return False
    parts = ip.split(".")
    return all(0 <= int(p) <= 255 for p in parts)


def _apply_ryu_acl(ip: str, action: str) -> Dict[str, Any]:
    if action == "deny":
        flow_expr = f"priority=400,ip,nw_src={ip},actions=drop"
        command_no_sudo = f"ovs-ofctl -O OpenFlow13 add-flow s1 '{flow_expr}'"
        command_sudo = f"sudo -n ovs-ofctl -O OpenFlow13 add-flow s1 '{flow_expr}'"
    else:
        flow_expr = f"priority=400,ip,nw_src={ip}"
        command_no_sudo = f"ovs-ofctl -O OpenFlow13 --strict del-flows s1 '{flow_expr}'"
        command_sudo = f"sudo -n ovs-ofctl -O OpenFlow13 --strict del-flows s1 '{flow_expr}'"

    result = _safe_shell(command_no_sudo)
    if result.get("ok"):
        return result

    fallback = _safe_shell(command_sudo)
    if fallback.get("ok"):
        return fallback

    return {
        "ok": False,
        "error": "failed to apply Ryu ACL (check ovs-ofctl permissions or run with sudo rights)",
        "stdout": fallback.get("stdout") or result.get("stdout"),
        "stderr": fallback.get("stderr") or result.get("stderr"),
        "command": fallback.get("command") or result.get("command"),
    }


def _apply_vnf_acl(ip: str, action: str) -> Dict[str, Any]:
    endpoint = "block_ip" if action == "deny" else "unblock_ip"
    cmd = (
        "docker exec fw-vnf python -c "
        f"\"import requests; r=requests.post('http://127.0.0.1:8080/admin/{endpoint}', json={{'ip':'{ip}'}}, timeout=3); "
        "print(r.status_code); print(r.text)\""
    )
    return _safe_shell(cmd)


def _append_jsonl(path: Path, event: str, payload: Dict[str, Any]):
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "payload": payload,
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def _simulator_snapshot() -> Dict[str, Any]:
    if SIM_VNF["running"]:
        jitter = random.randint(-4, 6)
        SIM_VNF["traffic_pps"] = max(5, SIM_VNF["traffic_pps"] + jitter)
        if SIM_VNF["mode"] == "attack":
            SIM_VNF["blocked"] += random.randint(6, 20)
            SIM_VNF["allowed"] += random.randint(1, 5)
        else:
            SIM_VNF["allowed"] += random.randint(3, 9)
            SIM_VNF["blocked"] += random.randint(0, 2)
        SIM_VNF["updated_at"] = datetime.now(timezone.utc).isoformat()

    return dict(SIM_VNF)


def _topology_graph() -> Dict[str, Any]:
    controller = _controller_status()
    sim = _simulator_snapshot()
    return {
        "nodes": [
            {"id": "ryu", "label": "Ryu Controller", "type": "controller", "up": controller.get("running", False)},
            {"id": "s1", "label": "Open vSwitch s1", "type": "switch", "up": True},
            {"id": "h1", "label": "h1 Client", "type": "host", "up": True},
            {"id": "h2", "label": "h2 Server", "type": "host", "up": True},
            {"id": "h3", "label": "h3 Attacker", "type": "host", "up": True},
            {"id": "sim_vnf", "label": "VNF Simulator", "type": "vnf", "up": sim.get("running", False)},
        ],
        "links": [
            ["ryu", "s1"],
            ["h1", "s1"],
            ["h2", "s1"],
            ["h3", "s1"],
            ["sim_vnf", "s1"],
        ],
    }


@app.route("/")
def index():
    return render_template("index.html", updated_at=datetime.now(timezone.utc).isoformat())


@app.route("/ryu-lab")
def ryu_lab_page():
    return render_template("ryu_lab.html", updated_at=datetime.now(timezone.utc).isoformat())


@app.route("/vnf-lab")
def vnf_lab_page():
    return render_template("vnf_lab.html", updated_at=datetime.now(timezone.utc).isoformat())


@app.route("/security-lab")
def security_lab_page():
    return render_template("security_lab.html", updated_at=datetime.now(timezone.utc).isoformat())


@app.get("/api/status")
def status():
    return jsonify(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "controller": _controller_status(),
            "services": _compose_ps(),
            "events": _event_summary(),
        }
    )


@app.get("/api/logs/<name>")
def get_logs(name: str):
    if name not in ALLOWED_LOGS:
        return jsonify({"error": "invalid log source"}), 404

    limit = int(request.args.get("limit", "80"))
    limit = max(1, min(limit, 500))

    target = ALLOWED_LOGS[name]
    lines = _tail_file(target, limit)
    return jsonify({"name": name, "path": str(target), "lines": lines, "count": len(lines)})


@app.post("/api/logs/clear")
def clear_logs():
    for path in ALLOWED_LOGS.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    return jsonify({"ok": True, "message": "all logs cleared"})


@app.post("/api/control/<action>")
def control(action: str):
    controls = {
        "vnf_up": "docker compose up -d --build",
        "vnf_down": "docker compose down",
        "controller_stop": "docker rm -f ryu-controller >/dev/null 2>&1 || true; pkill -f 'ryu\\.cmd\\.manager|ryu-manager.*controller/ryu_app\\.py' >/dev/null 2>&1 || true",
        "controller_start_docker": (
            "docker build -t nfv-ryu-py3 -f controller/Dockerfile . && "
            "docker rm -f ryu-controller >/dev/null 2>&1 || true && "
            "docker run -d --name ryu-controller -p 6633:6633 -p 6653:6653 "
            "-v ./controller:/app/controller -v ./logs:/logs -e CONTROLLER_LOG=/logs/controller_events.jsonl nfv-ryu-py3"
        ),
        "controller_start_local": (
            "python3 -m ryu.cmd.manager controller/ryu_app.py > logs/ryu.log 2>&1 &"
        ),
    }

    cmd = controls.get(action)
    if not cmd:
        return jsonify({"ok": False, "error": "invalid action"}), 404

    result = _safe_shell(cmd)
    return jsonify(result), (200 if result.get("ok") else 500)


@app.get("/api/ryu-lab/status")
def ryu_lab_status():
    summary = _event_summary()
    firewall_alerts = summary.get("firewall", {}).get("event_counts", {}).get("blocked", 0)
    honeypot_hits = summary.get("honeypot", {}).get("event_counts", {}).get("captured", 0)
    ddos = summary.get("controller", {}).get("event_counts", {}).get("ddos_detected", 0)
    return jsonify(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "controller": _controller_status(),
            "simulator": _simulator_snapshot(),
            "topology": _topology_graph(),
            "security": {
                "ddos_detected": ddos,
                "firewall_blocked": firewall_alerts,
                "honeypot_captured": honeypot_hits,
            },
        }
    )


@app.post("/api/simulator/control/<action>")
def simulator_control(action: str):
    now_iso = datetime.now(timezone.utc).isoformat()

    if action == "start":
        SIM_VNF["running"] = True
        SIM_VNF["mode"] = "normal"
        SIM_VNF["traffic_pps"] = max(12, SIM_VNF["traffic_pps"])
        SIM_VNF["updated_at"] = now_iso
        _append_jsonl(ALLOWED_LOGS["firewall"], "sim_vnf_started", {"name": SIM_VNF["name"]})
    elif action == "stop":
        SIM_VNF["running"] = False
        SIM_VNF["mode"] = "idle"
        SIM_VNF["traffic_pps"] = 0
        SIM_VNF["updated_at"] = now_iso
        _append_jsonl(ALLOWED_LOGS["firewall"], "sim_vnf_stopped", {"name": SIM_VNF["name"]})
    elif action == "normal":
        SIM_VNF["running"] = True
        SIM_VNF["mode"] = "normal"
        SIM_VNF["traffic_pps"] = random.randint(18, 40)
        SIM_VNF["allowed"] += random.randint(5, 20)
        SIM_VNF["updated_at"] = now_iso
        _append_jsonl(ALLOWED_LOGS["firewall"], "sim_normal_traffic", {"pps": SIM_VNF["traffic_pps"]})
    elif action == "attack":
        SIM_VNF["running"] = True
        SIM_VNF["mode"] = "attack"
        SIM_VNF["traffic_pps"] = random.randint(180, 320)
        SIM_VNF["blocked"] += random.randint(30, 90)
        SIM_VNF["updated_at"] = now_iso
        _append_jsonl(ALLOWED_LOGS["controller"], "ddos_detected", {"src_ip": "10.0.0.3", "pps": SIM_VNF["traffic_pps"], "source": "simulator"})
        _append_jsonl(ALLOWED_LOGS["controller"], "honeypot_redirect", {"src_ip": "10.0.0.3", "honeypot_ip": "10.0.0.30", "source": "simulator"})
        _append_jsonl(ALLOWED_LOGS["honeypot"], "captured", {"src_ip": "10.0.0.3", "path": "sim-attack"})
    elif action == "reset":
        SIM_VNF["running"] = False
        SIM_VNF["mode"] = "idle"
        SIM_VNF["traffic_pps"] = 0
        SIM_VNF["allowed"] = 0
        SIM_VNF["blocked"] = 0
        SIM_VNF["updated_at"] = now_iso
        _append_jsonl(ALLOWED_LOGS["firewall"], "sim_metrics_reset", {"name": SIM_VNF["name"]})
    else:
        return jsonify({"ok": False, "error": "invalid simulator action"}), 404

    return jsonify({"ok": True, "action": action, "simulator": _simulator_snapshot()})


@app.get("/api/access/users")
def access_users():
    return jsonify({"users": KNOWN_USERS})


@app.get("/api/access/policy")
def access_policy():
    return jsonify(_load_policy())


@app.post("/api/access/ryu")
def access_ryu():
    payload = request.get_json(silent=True) or {}
    ip = str(payload.get("ip", "")).strip()
    action = str(payload.get("action", "")).strip().lower()

    if action not in {"allow", "deny"}:
        return jsonify({"ok": False, "error": "invalid action"}), 400
    if not _validate_ip(ip):
        return jsonify({"ok": False, "error": "invalid ip"}), 400

    result = _apply_ryu_acl(ip, action)
    if not result.get("ok"):
        return jsonify(result), 500

    policy = _load_policy()
    denied = set(policy.get("ryu_denied_ips", []))
    if action == "deny":
        denied.add(ip)
    else:
        denied.discard(ip)
    policy["ryu_denied_ips"] = sorted(denied)
    _save_policy(policy)
    _append_jsonl(ALLOWED_LOGS["controller"], "manual_access_policy", {"layer": "ryu", "action": action, "ip": ip})

    return jsonify({"ok": True, "layer": "ryu", "action": action, "ip": ip, "policy": policy})


@app.post("/api/access/vnf")
def access_vnf():
    payload = request.get_json(silent=True) or {}
    ip = str(payload.get("ip", "")).strip()
    action = str(payload.get("action", "")).strip().lower()

    if action not in {"allow", "deny"}:
        return jsonify({"ok": False, "error": "invalid action"}), 400
    if not _validate_ip(ip):
        return jsonify({"ok": False, "error": "invalid ip"}), 400

    result = _apply_vnf_acl(ip, action)
    if not result.get("ok"):
        return jsonify(result), 500

    policy = _load_policy()
    blocked = set(policy.get("vnf_blocked_ips", []))
    if action == "deny":
        blocked.add(ip)
    else:
        blocked.discard(ip)
    policy["vnf_blocked_ips"] = sorted(blocked)
    _save_policy(policy)
    _append_jsonl(ALLOWED_LOGS["firewall"], "manual_access_policy", {"layer": "vnf", "action": action, "ip": ip})

    return jsonify({"ok": True, "layer": "vnf", "action": action, "ip": ip, "policy": policy})


if __name__ == "__main__":
    host = os.getenv("WEB_CONTROL_HOST", "0.0.0.0")
    port = int(os.getenv("WEB_CONTROL_PORT", "5050"))
    app.run(host=host, port=port, debug=False)
