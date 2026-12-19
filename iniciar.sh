#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, httpx, pydantic, PIL, numpy, dotenv, pytest' 2>/dev/null; then
  .venv/bin/python -m pip install -r requirements.txt
fi
if [ "${1:-}" = whatsapp ]; then
  shift
  umask 077
  exec .venv/bin/python -m herramientas.whatsapp_local "$@"
fi
exec .venv/bin/python -m obra
