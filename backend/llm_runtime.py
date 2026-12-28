"""One inference lane for the configured local model."""

import os
import threading
import json
import httpx
import uuid
from openai.types.chat import ChatCompletion
from backend.ollama_loader import (
    configured_device, ensure_ollama_ready, get_base_host, get_loaded_model,
    model_is_ready, model_options, model_uses_device,
)
from backend.guardrails import safe_messages, totals
from backend.inference_queue import lane, snapshot
import time

_stats_lock = threading.Lock()
_stats = {"requests": 0, "completed": 0, "failed": 0, "active": False, "last_duration_seconds": None, "last_error": None}


def configured_model():
    return os.getenv("OLLAMA_MODEL", "qwen3:0.6b")


def model_status():
    selected = configured_model()
    device = configured_device()
    loaded = get_loaded_model(selected)
    size = int(loaded.get("size") or 0)
    vram = int(loaded.get("size_vram") or 0)
    ready = model_uses_device(loaded, device)
    with _stats_lock:
        stats = {**_stats, **snapshot(), "guardrails": totals()}
    return {"model": selected, "loaded": bool(loaded), "device": device, "ready": ready,
            "gpu_resident": model_uses_device(loaded, "gpu"),
            "processor": f"100% {device.upper()}" if ready else f"Not {device.upper()} ready",
            "model_bytes": size, "vram_bytes": vram,
            "gpu_percent": min(100, round(vram / size * 100, 1)) if size else 0,
            "context_length": loaded.get("context_length"), "inference": stats}


def complete_chat(*, model, messages, tools=None, tool_choice=None, temperature=0.2, max_tokens=1000,
                  base_url=None, api_key="ollama", interactive=False):
    if model != configured_model():
        raise RuntimeError(f"Agent model '{model}' differs from Nova's configured local model '{configured_model()}'.")
    device = configured_device()
    target = get_base_host()
    messages = safe_messages(messages)
    with lane(interactive) as admitted:
        if not model_is_ready(model) and not ensure_ollama_ready(model):
            if device == "cpu":
                raise RuntimeError(f"'{model}' is not verified for CPU-only inference.")
            raise RuntimeError(f"'{model}' is not fully GPU-resident. CPU/RAM inference is blocked.")
        started = time.monotonic()
        client = None
        with _stats_lock:
            _stats.update(active=True, requests=_stats["requests"] + 1)
        try:
            timeout = 90 if device == "cpu" else 45
            client = httpx.Client(timeout=max(1, timeout - (time.monotonic() - admitted)), trust_env=False)
            for item in messages:
                for call in item.get("tool_calls") or []:
                    raw = call["function"].get("arguments")
                    if isinstance(raw, str):
                        call["function"]["arguments"] = json.loads(raw)
            arguments = {"model": model, "messages": messages, "stream": False, "think": False, "keep_alive": -1,
                         "options": {**model_options(),
                                     "temperature": temperature, "num_predict": min(max_tokens, 1000)}}
            if tools:
                arguments["tools"] = tools
            raw = client.post(target + "/api/chat", json=arguments)
            raw.raise_for_status()
            body = raw.json()
            if body.get("model") != model:
                raise RuntimeError("Unexpected model in the local response.")
            msg = body["message"]
            for call in msg.get("tool_calls") or []:
                call["id"] = "call_" + uuid.uuid4().hex
                call["type"] = "function"
                call["function"]["arguments"] = json.dumps(call["function"]["arguments"])
            before, after = body.get("prompt_eval_count", 0), body.get("eval_count", 0)
            response = ChatCompletion(id=uuid.uuid4().hex, object="chat.completion", model=model, created=int(time.time()),
                        usage={"prompt_tokens": before, "completion_tokens": after, "total_tokens": before+after},
                        choices=[{"index": 0, "message": {k: msg[k] for k in ("role","content","tool_calls") if k in msg},
                                  "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}])
            if not model_is_ready(model):
                raise RuntimeError(f"Verified {device.upper()} placement was lost during inference. Response rejected.")
            with _stats_lock:
                _stats.update(completed=_stats["completed"] + 1, last_error=None)
            return response
        except Exception as error:
            with _stats_lock:
                _stats.update(failed=_stats["failed"] + 1, last_error=type(error).__name__)
            raise
        finally:
            if client is not None:
                client.close()
            with _stats_lock:
                _stats.update(active=False, last_duration_seconds=round(time.monotonic() - started, 2))
