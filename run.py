"""Run the Nova API. Start the frontend separately with npm run dev."""

import argparse
import errno
import os
from pathlib import Path
import socket

from dotenv import load_dotenv
import uvicorn


def bind_listener(host: str, port: int) -> socket.socket:
    """Reserve the port before application startup and hand it to Uvicorn."""
    listener = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1" if host == "localhost" else host, port))
        return listener
    except OSError:
        listener.close()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--razorpay-test", action="store_true", help="Use isolated Razorpay test checkout with test keys.")
    parser.add_argument("--port", type=int, help="Override the API port for this launch.")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    if args.razorpay_test:
        os.environ["PAYMENT_MODE"] = "razorpay_test"

    host = os.getenv("HOST", "127.0.0.1")
    port = args.port if args.port is not None else int(os.getenv("PORT", "8000"))
    if host not in {"127.0.0.1", "localhost", "::1", "0.0.0.0", "::"}:
        parser.error("Use a loopback or wildcard host so the AI shopper browser can reach the API.")
    if not 1 <= port <= 65535:
        parser.error("API port must be between 1 and 65535.")
    display_host = f"[{host}]" if ":" in host else host
    address = f"http://{display_host}:{port}"
    try:
        listener = bind_listener(host, port)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048:
            raise SystemExit(
                f"Port {port} is already in use. If Nova is already running, open {address}/api/health "
                f"or use the existing storefront. To switch ports, use --port and update NOVA_API_TARGET."
            ) from None
        raise SystemExit(f"Cannot bind {address}. {exc.strerror or exc}") from None

    with listener:
        local_host = {"0.0.0.0": "127.0.0.1", "::": "[::1]"}.get(host, display_host)
        os.environ["NOVA_LOCAL_API_URL"] = f"http://{local_host}:{port}"
        print(f"Nova API:      {address}")
        print(f"API docs:      {address}/docs")
        print(f"Frontend:      {os.getenv('FRONTEND_URL', 'http://127.0.0.1:5173')} (npm run dev in frontend/)")
        config = uvicorn.Config("backend.main:app", host=host, port=port, workers=1)
        server = uvicorn.Server(config)
        server.run(sockets=[listener])
        if not server.started:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
