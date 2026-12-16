#!/bin/sh
set -e

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  alembic upgrade head
fi

if [ "${SEED_DEMO_ON_STARTUP:-false}" = "true" ]; then
  python -m scripts.seed_demo_data
fi

exec "$@"
