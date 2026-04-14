#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/logs"
mkdir -p "$LOG_DIR"
touch "$LOG_DIR/controller_events.jsonl" "$LOG_DIR/firewall_events.jsonl" "$LOG_DIR/lb_events.jsonl" "$LOG_DIR/honeypot_events.jsonl"
touch "$LOG_DIR/web_control.log"

cd "$ROOT_DIR"

ensure_dashboard_deps() {
	if python3 -c "import flask, requests" >/dev/null 2>&1; then
		return
	fi

	echo "Dashboard dependencies not found. Installing Flask + Requests..."
	if [[ -n "${VIRTUAL_ENV:-}" ]]; then
		python3 -m pip install flask requests
	elif command -v pip3 >/dev/null 2>&1; then
		pip3 install --user flask requests
	else
		python3 -m pip install --user flask requests
	fi
}

start_dashboard() {
	local enabled="${ENABLE_DASHBOARD:-1}"
	if [[ "$enabled" != "1" ]]; then
		echo "Dashboard disabled (ENABLE_DASHBOARD=$enabled)"
		return
	fi

	ensure_dashboard_deps

	local host="${WEB_CONTROL_HOST:-0.0.0.0}"
	local port="${WEB_CONTROL_PORT:-5050}"
	local pybin="python3"
	if [[ -n "${VIRTUAL_ENV:-}" ]] && [[ -x "$VIRTUAL_ENV/bin/python" ]]; then
		pybin="$VIRTUAL_ENV/bin/python"
	fi

	pkill -f "web_control/app.py" >/dev/null 2>&1 || true
	nohup env WEB_CONTROL_HOST="$host" WEB_CONTROL_PORT="$port" "$pybin" web_control/app.py > "$LOG_DIR/web_control.log" 2>&1 &
	echo "Web Control Center started: http://127.0.0.1:${port}"
}

ensure_mininet() {
	if command -v mn >/dev/null 2>&1; then
		return
	fi

	echo "Mininet not found. Installing Mininet and Open vSwitch..."
	sudo apt update
	sudo apt install -y mininet openvswitch-switch
}

ensure_local_ryu() {
	if python3 -c "import ryu" >/dev/null 2>&1; then
		return
	fi

	echo "Ryu not found. Installing Ryu..."
	if [[ -n "${VIRTUAL_ENV:-}" ]]; then
		python3 -m pip install "setuptools<58" wheel
		python3 -m pip install ryu
	elif command -v pip3 >/dev/null 2>&1; then
		pip3 install --user "setuptools<58" wheel
		pip3 install --user ryu
	else
		python3 -m pip install --user "setuptools<58" wheel
		python3 -m pip install --user ryu
	fi
}

start_local_ryu() {
	local pybin="python3"
	if [[ -n "${VIRTUAL_ENV:-}" ]] && [[ -x "$VIRTUAL_ENV/bin/python" ]]; then
		pybin="$VIRTUAL_ENV/bin/python"
	fi

	nohup "$pybin" -m ryu.cmd.manager controller/ryu_app.py > "$LOG_DIR/ryu.log" 2>&1 &
}

cleanup_ryu_containers() {
	if ! command -v docker >/dev/null 2>&1; then
		return
	fi

	# Remove any existing osrg/ryu containers to avoid 6633/6653 port conflicts.
	local ids
	ids="$(docker ps -aq --filter ancestor=osrg/ryu)"
	if [[ -n "$ids" ]]; then
		docker rm -f $ids >/dev/null 2>&1 || true
	fi
}

start_py3_ryu_container() {
	echo "Trying Python3-compatible Ryu controller container"
	if ! docker image inspect nfv-ryu-py3 >/dev/null 2>&1; then
		docker build -t nfv-ryu-py3 -f controller/Dockerfile . >/dev/null
	fi
	docker run -d \
		--name ryu-controller \
		-p 6633:6633 \
		-p 6653:6653 \
		-v "$ROOT_DIR/controller:/app/controller" \
		-v "$LOG_DIR:/logs" \
		-e CONTROLLER_LOG=/logs/controller_events.jsonl \
		nfv-ryu-py3 >/dev/null 2>&1 || true
	sleep 2
	if [[ "$(docker inspect -f '{{.State.Running}}' ryu-controller 2>/dev/null || echo false)" == "true" ]]; then
		controller_started=1
		docker logs ryu-controller --tail 200 > "$LOG_DIR/ryu.log" 2>&1 || true
	else
		docker logs ryu-controller --tail 200 > "$LOG_DIR/ryu.log" 2>&1 || true
		docker rm -f ryu-controller >/dev/null 2>&1 || true
	fi
}

echo "[1/4] Building and starting VNFs..."
docker compose up -d --build

echo "[2/4] Starting Ryu controller..."
docker rm -f ryu-controller >/dev/null 2>&1 || true
pkill -f "ryu-manager controller/ryu_app.py" >/dev/null 2>&1 || true

controller_started=0

if command -v docker >/dev/null 2>&1; then
	# Default: use Python3-compatible image for custom app.
	start_py3_ryu_container
fi

if [[ "$controller_started" -eq 0 ]] && [[ "${USE_OSRG_RYU:-0}" == "1" ]] && command -v docker >/dev/null 2>&1 && docker image inspect osrg/ryu >/dev/null 2>&1; then
	echo "USE_OSRG_RYU=1 set, trying legacy osrg/ryu image"
	cleanup_ryu_containers
	docker run -d \
		--name ryu-controller \
		-p 6633:6633 \
		-p 6653:6653 \
		-v "$ROOT_DIR/controller:/app/controller" \
		-v "$LOG_DIR:/logs" \
		-e CONTROLLER_LOG=/logs/controller_events.jsonl \
		osrg/ryu \
		ryu-manager /app/controller/ryu_app.py >/dev/null 2>&1 || true
	sleep 2
	if [[ "$(docker inspect -f '{{.State.Running}}' ryu-controller 2>/dev/null || echo false)" == "true" ]]; then
		controller_started=1
		docker logs ryu-controller --tail 200 > "$LOG_DIR/ryu.log" 2>&1 || true
	else
		docker logs ryu-controller --tail 200 > "$LOG_DIR/ryu.log" 2>&1 || true
		docker rm -f ryu-controller >/dev/null 2>&1 || true
	fi
fi

if [[ "$controller_started" -eq 0 ]]; then
	echo "Starting local Ryu controller"
	ensure_local_ryu
	start_local_ryu
fi

if [[ "$controller_started" -eq 0 ]]; then
	if ! pgrep -af "ryu.cmd.manager|ryu-manager" >/dev/null 2>&1; then
		echo "Failed to start Ryu controller. Check logs/ryu.log"
		exit 1
	fi
	controller_started=1
fi

echo "[3/4] Waiting for controller startup..."
sleep 2

echo "[4/5] Starting Web Control Center..."
start_dashboard

echo "[5/5] Launching Mininet topology..."
ensure_mininet
sudo -E python3 topology/mininet_topo.py --controller-ip 127.0.0.1 --controller-port 6633 --with-vnfs
