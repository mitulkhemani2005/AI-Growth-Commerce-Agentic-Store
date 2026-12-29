#!/bin/sh
set -eu

exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1 \
    --timeout-graceful-shutdown 60 --proxy-headers \
    --forwarded-allow-ips "${NOVA_TRUSTED_PROXY_IPS:-127.0.0.1}"
