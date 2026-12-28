"""One bounded inference lane with an admission deadline and FIFO within priority."""
from contextlib import contextmanager
from itertools import count
import os
import threading
import time

_condition = threading.Condition()
_waiting = []
_active = False
_seq = count()
_metrics = {"rejected": 0, "last_queue_ms": 0, "max_queue_ms": 0}


def snapshot():
    with _condition:
        return {**_metrics, "waiting": len(_waiting), "capacity": int(os.getenv("NOVA_INFERENCE_QUEUE", "8"))}


@contextmanager
def lane(interactive=False):
    global _active
    started = time.monotonic()
    deadline = started + float(os.getenv("NOVA_QUEUE_TIMEOUT", "12"))
    ticket = (0 if interactive else 1, next(_seq))
    with _condition:
        if len(_waiting) >= int(os.getenv("NOVA_INFERENCE_QUEUE", "8")):
            _metrics["rejected"] += 1
            raise TimeoutError("Local model queue is full")
        _waiting.append(ticket)
        try:
            while _active or min(_waiting) != ticket:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _metrics["rejected"] += 1
                    raise TimeoutError("Local model queue deadline exceeded")
                _condition.wait(remaining)
            wait_ms = round((time.monotonic() - started) * 1000)
            _metrics.update(last_queue_ms=wait_ms, max_queue_ms=max(wait_ms, _metrics["max_queue_ms"]))
            _active = True
        finally:
            _waiting.remove(ticket)
            _condition.notify_all()
    try:
        yield started
    finally:
        with _condition:
            _active = False
            _condition.notify_all()
