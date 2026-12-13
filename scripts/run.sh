#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -d .venv ]]; then python3 -m venv .venv; fi
.venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 200000 --ws-max-queue 16
