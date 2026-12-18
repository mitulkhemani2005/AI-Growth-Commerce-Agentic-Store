"""Run with python -m backend.worker when NOVA_WORKER_MODE=external."""
import asyncio
from backend import database
from backend.config import AI_ENABLED, BACKGROUND_AGENTS_ENABLED
from backend.operations import consume, external, background_worker, sync_controls
from backend.access import check_config
from backend.ollama_loader import ensure_ollama_ready


async def main():
    if not external() or not database.ENABLED:
        raise SystemExit("Use external worker mode with SQL storage.")
    check_config()
    database.import_snapshots()
    sync_controls()
    if BACKGROUND_AGENTS_ENABLED and (not AI_ENABLED or await asyncio.to_thread(ensure_ollama_ready)):
        background_worker.start()
    try:
        await consume()
    finally:
        background_worker.stop()


if __name__ == "__main__":
    asyncio.run(main())
