#!/usr/bin/env bash
# Codespaces start hook for the Subnet Router demo.
# Runs the README quick start (venv plus requirements), then starts
# ./run.sh fully detached so the service stays up on port 8090.
# Everything is logged to codespace-start.log in the workspace root;
# the server output goes to router-server.log.
set -u
cd /workspaces/subnet-router || exit 1
LOG=/workspaces/subnet-router/codespace-start.log
SRVLOG=/workspaces/subnet-router/router-server.log
{
  echo "=== start $(date -u +%FT%TZ) ==="
  python3 --version
  if [ ! -x venv/bin/uvicorn ]; then
    python3 -m venv venv || echo "venv creation failed"
    ./venv/bin/pip install --upgrade pip
  fi
  ./venv/bin/pip install -r requirements-full.txt
  echo "pip install exit: $?"
  if pgrep -f "uvicorn router.app:app" >/dev/null 2>&1; then
    echo "router already running"
  else
    setsid nohup ./run.sh > "$SRVLOG" 2>&1 < /dev/null &
    echo "router launched, pid $!"
  fi
  for i in $(seq 1 24); do
    if curl -s -o /dev/null --max-time 3 http://localhost:8090/v1/status; then
      echo "router answering on 8090 after ${i} tries"
      break
    fi
    if ! pgrep -f "uvicorn router.app:app" >/dev/null 2>&1; then
      echo "router process died, relaunching once"
      setsid nohup ./run.sh > "$SRVLOG" 2>&1 < /dev/null &
    fi
    sleep 5
  done
  curl -s --max-time 3 http://localhost:8090/v1/status > /dev/null && echo "final check: up" || echo "final check: NOT answering"
  echo "=== done $(date -u +%FT%TZ) ==="
} >> "$LOG" 2>&1
