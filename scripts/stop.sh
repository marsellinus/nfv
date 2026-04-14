#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "Stopping Mininet/OVS remnants..."
sudo mn -c || true

echo "Stopping Ryu..."
docker rm -f ryu-controller >/dev/null 2>&1 || true
docker ps -aq --filter ancestor=osrg/ryu | xargs -r docker rm -f >/dev/null 2>&1 || true
pkill -f "ryu-manager controller/ryu_app.py" >/dev/null 2>&1 || true
pkill -f "ryu.cmd.manager controller/ryu_app.py" >/dev/null 2>&1 || true

echo "Stopping Web Control Center..."
pkill -f "web_control/app.py" >/dev/null 2>&1 || true

echo "Stopping VNF containers..."
docker compose down -v || true

echo "Done."
