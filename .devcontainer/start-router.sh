#!/usr/bin/env bash
# Codespaces start hook for the Subnet Router demo.
# Runs the README quick start (venv plus requirements), then starts
# ./run.sh in the background so the service stays up on port 8090.
# Everything is logged to codespace-start.log in the workspace root;
# the server output goes to router-server.log.
set -u
cd /workspaces/subnet-router || exit 1
LOG=/workspaces/subnet-router/codespace-start.log
{
  echo "=== start $(date -u +%FT%TZ) ==="
  if [ ! -x venv/bin/uvicorn ]; then
    python3 -m venv venv
    ./venv/bin/pip install --upgrade pip
    ./venv/bin/pip install -r requirements.txt
  fi
  if pgrep -f "uvicorn router.app:app" >/dev/null 2>&1; then
    echo "router already running"
  else
    nohup ./run.sh > /workspaces/subnet-router/router-server.log 2>&1 &
    echo "router started, pid $!"
  fi
  echo "=== done $(date -u +%FT%TZ) ==="
} >> "$LOG" 2>&1
