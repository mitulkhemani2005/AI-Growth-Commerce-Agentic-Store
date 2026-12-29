"""Shared Nova configuration. Environment variables override the project .env."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
# Runtime changes stay outside version control. Bootstrap the local demo once.
_mode = os.getenv("PAYMENT_MODE", "demo").strip().lower()
RAZORPAY_TEST = _mode == "razorpay_test"
_gateway = _mode in {"razorpay", "razorpay_test"}
_access = os.getenv("NOVA_ACCESS_MODE", "local")
_profile = "gateway-test" if RAZORPAY_TEST else "gateway" if _gateway else {
    "local": "store",
    "public_demo": "public-demo",
}.get(_access, "server")
DATA_DIR = Path(os.getenv("NOVA_DATA_DIR") or BASE_DIR / ".runtime" / _profile).resolve()
if not os.getenv("NOVA_DATA_DIR") and not DATA_DIR.exists():
    import shutil
    import tempfile
    DATA_DIR.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DATA_DIR.parent) as tmp:
        staging = Path(tmp) / "store"
        staging.mkdir()
        for seed in (BASE_DIR / "data").glob("*.json"):
            if _profile != "store" and seed.name != "inventory.json":
                continue
            shutil.copyfile(seed, staging / seed.name)
        try:
            staging.rename(DATA_DIR)
        except FileExistsError:
            pass


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def data_file(name: str) -> str:
    return str(DATA_DIR / name)


AI_ENABLED = env_bool("AI_ENABLED", True)
BACKGROUND_AGENTS_ENABLED = env_bool("BACKGROUND_AGENTS_ENABLED", True)
PAYMENT_MODE = "razorpay" if _gateway else _mode
if PAYMENT_MODE not in {"demo", "razorpay"}:
    raise ValueError("PAYMENT_MODE must be demo, razorpay_test or razorpay")
