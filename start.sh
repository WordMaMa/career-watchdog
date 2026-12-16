#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p data logs adapters/generated
if [ ! -f .env ]; then cp .env.example .env; fi
if [ "${1:-}" = "--docker" ]; then
    export CAREER_WATCHDOG_UID="$(id -u)" CAREER_WATCHDOG_GID="$(id -g)"
    exec docker compose up -d --build
fi
if [ ! -x .venv/bin/python ]; then
    python3.12 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium --only-shell
exec .venv/bin/python main.py "$@"
