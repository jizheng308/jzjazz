#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export PATH="$HOME/.local/bin:$PATH"

if [[ ! -f samples/sample.tif ]]; then
  python3 samples/generate_sample.py
fi

cd "$ROOT/backend"
exec python3 -m uvicorn main:app --host 0.0.0.0 --port 8000
