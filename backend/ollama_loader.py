import os
import json
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from typing import Optional, Dict, Any, List

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_ollama_http = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def uses_host_ollama() -> bool:
    return os.getenv("NOVA_USE_HOST_OLLAMA", "false") == "true"


def uses_external_ollama() -> bool:
    return uses_host_ollama() or os.getenv("NOVA_OLLAMA_EXTERNAL", "false") == "true"


def get_base_host() -> str:
    """Resolve the deployment's configured origin for native Ollama API requests."""
    url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/").removesuffix("/v1")
    invalid_origin = "OLLAMA_BASE_URL must be an HTTP(S) origin, optionally ending in /v1."
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as error:
        raise RuntimeError(invalid_origin) from error
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username is not None or parsed.path or parsed.query or parsed.fragment):
        raise RuntimeError(invalid_origin)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        if uses_host_ollama() or not uses_external_ollama():
            raise RuntimeError("Only a loopback Ollama endpoint is permitted.")
        return url
    if uses_host_ollama():
        suffix = f":{port}" if port is not None else ""
        return f"{parsed.scheme}://host.docker.internal{suffix}"
    return url.replace("http://localhost", "http://127.0.0.1")


def is_ollama_running(host: Optional[str] = None) -> bool:
    """Checks if the Ollama daemon is reachable."""
    try:
        host = host or get_base_host()
        req = urllib.request.Request(f"{host}/api/tags", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with _ollama_http.open(req, timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def get_available_models(host: Optional[str] = None) -> List[str]:
    """Returns a list of model tags available in the local Ollama instance."""
    try:
        host = host or get_base_host()
        req = urllib.request.Request(f"{host}/api/tags", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with _ollama_http.open(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return [model["name"] for model in data.get("models", [])
                    if isinstance(model, dict) and isinstance(model.get("name"), str)]
    except Exception:
        return []


def get_running_models(host: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return the models currently loaded by Ollama and their memory usage."""
    try:
        host = host or get_base_host()
        req = urllib.request.Request(f"{host}/api/ps", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with _ollama_http.open(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return [model for model in data.get("models", []) if isinstance(model, dict)]
    except Exception:
        return []


def normalized_model_name(model_name: str) -> str:
    return model_name if ":" in model_name.rsplit("/", 1)[-1] else f"{model_name}:latest"


def get_loaded_model(model_name: str, host: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Find the exact local model, regardless of which processor Ollama uses."""
    normalized = normalized_model_name(model_name)
    if "cloud" in normalized.lower():
        return None
    for running in get_running_models(host):
        name = running.get("name") or running.get("model") or ""
        size = running.get("size")
        if isinstance(name, str) and normalized_model_name(name) == normalized and isinstance(size, int) and size > 0:
            return running
    return None


def preload_model(model_name: str, host: Optional[str] = None) -> bool:
    """Warm up the model and keep it loaded using Ollama's automatic placement."""
    try:
        host = host or get_base_host()
        payload = {
            "model": model_name,
            "keep_alive": -1,
            "options": {"num_ctx": int(os.environ.get("OLLAMA_NUM_CTX", "4096"))},
            "stream": False,
        }
        print(f"[Ollama Loader] Preloading '{model_name}' (keep_alive: Forever)...", flush=True)
        req = urllib.request.Request(
            f"{host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AgenticStoreLoader/1.0"}
        )
        with _ollama_http.open(req, timeout=60) as resp:
            if resp.status != 200:
                return False
        return get_loaded_model(model_name, host) is not None
    except urllib.error.HTTPError as e:
        print(f"[Ollama Loader Warning] Preload request returned HTTP {e.code}: {e.reason}", flush=True)
    except Exception as e:
        print(f"[Ollama Loader Warning] Failed to preload '{model_name}': {e}", flush=True)
    return False


def ensure_ollama_ready(preferred_model: Optional[str] = None) -> bool:
    """Reuse the configured local model or ask Ollama to load it."""
    target = normalized_model_name(preferred_model or os.getenv("OLLAMA_MODEL", "qwen3:0.6b"))
    if "cloud" in target.lower():
        return False
    try:
        host = get_base_host()
    except RuntimeError as error:
        print(f"[Ollama] {error}", flush=True)
        return False
    if get_loaded_model(target, host) is not None:
        return True
    if not is_ollama_running(host):
        print(f"[Ollama] Configured endpoint is unavailable at {host}.", flush=True)
        return False
    if target not in {normalized_model_name(name) for name in get_available_models(host)}:
        print(f"[Ollama] Configured local model '{target}' is not installed.", flush=True)
        return False
    return preload_model(target, host)


def unload_model_from_vram(model_name: str, host: Optional[str] = None) -> bool:
    """
    Send an unload request to Ollama with keep_alive=0 to release model memory.
    """
    payload = {
        "model": model_name,
        "keep_alive": 0
    }
    try:
        host = host or get_base_host()
        req = urllib.request.Request(
            f"{host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AgenticStoreLoader/1.0"}
        )
        with _ollama_http.open(req, timeout=3) as resp:
            return resp.status == 200
    except BaseException:
        return False


def unload_all_models_from_vram(host: Optional[str] = None) -> None:
    """
    Unload all models currently listed by Ollama.
    """
    try:
        host = host or get_base_host()
        if not is_ollama_running(host):
            return

        running = get_running_models(host)
        if not running:
            return

        for m in running:
            name = m.get("name") or m.get("model")
            if name:
                unload_model_from_vram(name, host)

        time.sleep(0.1)
        remaining = get_running_models(host)
        if not remaining:
            print("[Ollama Loader] Model memory released.", flush=True)
        else:
            for rem in remaining:
                r_name = rem.get("name") or rem.get("model")
                if r_name:
                    unload_model_from_vram(r_name, host)
    except BaseException:
        pass


