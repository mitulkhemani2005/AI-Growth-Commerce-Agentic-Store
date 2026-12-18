"""One inference lane for the configured, fully GPU-resident local model."""

import os
import threading
import json
import httpx
import uuid
from openai.types.chat import ChatCompletion
from backend.ollama_loader import get_base_host
from backend.guardrails import safe_messages, totals
from backend.inference_queue import lane, snapshot
import time

from backend.ollama_loader import model_is_fully_gpu_resident, ensure_ollama_ready, get_running_vram_models


_stats_lock = threading.Lock()
_stats = {"requests": 0, "completed": 0, "failed": 0, "active": False, "last_duration_seconds": None, "last_error": None}


def configured_model():
    return os.getenv("OLLAMA_MODEL", "qwen3:0.6b")


def gpu_status():
    selected = configured_model()
    models = get_running_vram_models()
    normalized = selected if ":" in selected else f"{selected}:latest"
    loaded = next((item for item in models if (item.get("name") or item.get("model")) == normalized), None)
    size = int((loaded or {}).get("size", 0))
    vram = int((loaded or {}).get("size_vram", 0))
    ready = size > 0 and vram >= size
    with _stats_lock:
        stats = {**_stats, **snapshot(), "guardrails": totals()}
    return {"model": selected, "loaded": loaded is not None, "gpu_resident": ready,
            "processor": "100% GPU" if ready else "Not GPU ready",
            "model_bytes": size, "vram_bytes": vram,
            "gpu_percent": min(100, round(vram / size * 100, 1)) if size else 0,
            "context_length": (loaded or {}).get("context_length"), "inference": stats}


def complete_chat(*, model, messages, tools=None, tool_choice=None, temperature=0.2, max_tokens=1000,
                  base_url=None, api_key="ollama", interactive=False):
    if model != configured_model():
        raise RuntimeError(f"Agent model '{model}' differs from Nova's configured GPU model '{configured_model()}'.")
    target = get_base_host()
    messages = safe_messages(messages)
    with lane(interactive) as admitted:
        if not model_is_fully_gpu_resident(model) and not ensure_ollama_ready(model):
            raise RuntimeError(f"'{model}' is not fully GPU-resident. CPU/RAM inference is blocked.")
        started = time.monotonic()
        client = None
        with _stats_lock:
            _stats.update(active=True, requests=_stats["requests"] + 1)
        try:
            client = httpx.Client(timeout=max(1, 45 - (time.monotonic() - admitted)), trust_env=False)
            for item in messages:
                for call in item.get("tool_calls") or []:
                    raw = call["function"].get("arguments")
                    if isinstance(raw, str):
                        call["function"]["arguments"] = json.loads(raw)
            arguments = {"model": model, "messages": messages, "stream": False, "think": False, "keep_alive": -1,
                         "options": {"num_ctx": int(os.getenv("OLLAMA_NUM_CTX", "4096")),
                                     "temperature": temperature, "num_predict": min(max_tokens, 1000)}}
            if tools:
                arguments["tools"] = tools
            raw = client.post(target.rstrip("/").removesuffix("/v1") + "/api/chat", json=arguments)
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
            if not model_is_fully_gpu_resident(model):
                raise RuntimeError("GPU residency was lost during inference; response rejected.")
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
