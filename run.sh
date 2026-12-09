#!/bin/sh
# Start the Subnet Router on port 8090.
set -e
cd "$(dirname "$0")"
exec ./venv/bin/uvicorn router.app:app --host 0.0.0.0 --port 8090
