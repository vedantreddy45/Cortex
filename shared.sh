#!/bin/sh
# Start the loopback-only accounts lab. The production container has a separate DB.
set -eu
cd "$(dirname "$0")"
export CORTEX_MODE=accounts
export CORTEX_DB="${CORTEX_DB:-data/accounts.sqlite}"
export PORT="${PORT:-8010}"
if [ ! -x .venv/bin/python ]; then
    echo 'Run ./run.sh once to prepare the local Python environment.' >&2
    exit 1
fi
.venv/bin/python -m cortex.accounts bootstrap
exec ./run.sh
