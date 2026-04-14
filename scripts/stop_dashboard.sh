#!/usr/bin/env bash
set -euo pipefail

pkill -f "web_control/app.py" >/dev/null 2>&1 || true
echo "Web control stopped."
