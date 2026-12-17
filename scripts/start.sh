#!/bin/sh
# Container entrypoint. On Render (free plan, no pre-deploy hook) set RUN_MIGRATIONS=1 to migrate first.
# A failed migration exits non-zero, so the new release never becomes healthy and the old one keeps serving.
set -e
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  python -m app.migrate
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log
