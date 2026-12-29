"""One-use browser test server. Never reuse a real data directory or credentials."""
import json
import os
from pathlib import Path
import sys
import tempfile

import uvicorn

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="nova-browser-") as path:
        gateway_test = os.getenv("NOVA_BROWSER_RESET_TEST") == "1"
        public_demo = os.getenv("NOVA_BROWSER_PUBLIC_DEMO") == "1"
        os.environ.update(NOVA_DATA_DIR=path, NOVA_STORAGE="sql", NOVA_DATABASE_URL="",
                          NOVA_ACCESS_MODE="public-demo" if public_demo else "local", NOVA_WORKER_MODE="embedded",
                          NOVA_ADMIN_TOKEN="", NOVA_CUSTOMER_TOKENS="{}",
                          PAYMENT_MODE="razorpay_test" if gateway_test else "demo",
                          RAZORPAY_KEY_ID="rzp_test_browser_reset" if gateway_test else "",
                          RAZORPAY_KEY_SECRET="disposable-reset-test" if gateway_test else "",
                          RAZORPAY_WEBHOOK_SECRET="", BACKGROUND_AGENTS_ENABLED="false",
                          BUYER_SIMULATION_ENABLED="false", AI_ENABLED="false", OLLAMA_MODEL="qwen3:0.6b")
        rows = json.loads((root / "data/inventory.json").read_text(encoding="utf-8"))
        for row in rows:
            row["STOCK_REMAINING"] = 10
        Path(path, "inventory.json").write_text(json.dumps(rows), encoding="utf-8")
        uvicorn.run("backend.main:app", host="127.0.0.1", port=18282, log_level="warning")
