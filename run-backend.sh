#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/backend"
source .venv/bin/activate
export APEX_DB="${APEX_DB:-$HOME/.apex-eda/apex.db}"
exec uvicorn apex.main:app --host 127.0.0.1 --port 8766
