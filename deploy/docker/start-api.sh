#!/bin/sh
set -eu

if [ "${NOVA_ACCESS_MODE:-local}" = "server" ] || [ "${NOVA_ACCESS_MODE:-local}" = "public-demo" ]; then
    set -- --proxy-headers --forwarded-allow-ips "${NOVA_TRUSTED_PROXY_IPS:-127.0.0.1}"
else
    case "${NOVA_BIND_IP:-127.0.0.1}" in
        127.0.0.1|::1) ;;
        *) echo 'Set NOVA_ACCESS_MODE=server or public-demo before publishing Nova beyond loopback.' >&2; exit 1 ;;
    esac
    set -- --no-proxy-headers
fi

exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1 --timeout-graceful-shutdown 60 "$@"
