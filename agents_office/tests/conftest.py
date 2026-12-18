"""Isolate the optional Office smoke suite from the developer's store."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]
_sandbox = tempfile.TemporaryDirectory(prefix="nova-office-tests-")
os.environ.update(NOVA_DATA_DIR=_sandbox.name, NOVA_DATABASE_URL="", NOVA_STORAGE="sql",
                  NOVA_ACCESS_MODE="local", NOVA_ADMIN_TOKEN="", PAYMENT_MODE="demo",
                  AI_ENABLED="false", OLLAMA_MODEL="qwen3:0.6b", BACKGROUND_AGENTS_ENABLED="false")
