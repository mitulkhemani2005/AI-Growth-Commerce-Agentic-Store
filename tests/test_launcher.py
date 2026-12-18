"""The launcher reserves its port before starting any Nova workers."""

import os
from pathlib import Path
import socket
import subprocess
import sys


def test_occupied_port_does_not_start_application(tmp_path):
    root = Path(__file__).resolve().parents[1]
    unused_store = tmp_path / "store"
    env = {**os.environ, "HOST": "127.0.0.1", "NOVA_DATA_DIR": str(unused_store)}
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as owner:
        owner.bind(("127.0.0.1", 0))
        owner.listen()
        port = owner.getsockname()[1]
        result = subprocess.run(
            [sys.executable, str(root / "run.py"), "--port", str(port)],
            cwd=root, env=env, capture_output=True, text=True, timeout=15,
        )
    assert result.returncode == 1
    assert f"Port {port} is already in use" in result.stderr
    assert "Starting" not in result.stdout
    assert not unused_store.exists()
