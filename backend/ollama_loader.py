import os
import json
import time
import subprocess
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from typing import Optional, Dict, Any, List

# Let Ollama choose GPU, mixed, or CPU placement based on available hardware.
os.environ.setdefault("OLLAMA_MAX_LOADED_MODELS", "1")
os.environ.setdefault("OLLAMA_NUM_PARALLEL", "1")
os.environ.setdefault("OLLAMA_MAX_QUEUE", "32")
# ─────────────────────────────────────────────────────────────────────────────

def get_ollama_models_dir() -> Optional[str]:
    """Retrieves the configured OLLAMA_MODELS directory, checking process and Windows registry/user env."""
    if os.environ.get("OLLAMA_MODELS"):
        return os.environ.get("OLLAMA_MODELS")
    
    # Check Windows User and Machine environment variables
    try:
        import winreg
        for hkey, subkey in [
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")
        ]:
            try:
                with winreg.OpenKey(hkey, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "OLLAMA_MODELS")
                    if val and os.path.exists(val):
                        return val
            except Exception:
                pass
    except Exception:
        pass
    
    # Common custom locations
    candidates = [
        r"D:\Users\khema\.ollama\models",
        os.path.expanduser(r"~\.ollama\models")
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def uses_host_ollama() -> bool:
    return os.getenv("NOVA_USE_HOST_OLLAMA", "false") == "true"


def get_base_host() -> str:
    """Resolve the configured loopback URL for native Ollama API requests."""
    url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/").removesuffix("/v1")
    parsed = urlsplit(url)
    if (parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username is not None or parsed.path or parsed.query or parsed.fragment):
        raise RuntimeError("Only a loopback Ollama endpoint is permitted.")
    if uses_host_ollama():
        port = f":{parsed.port}" if parsed.port is not None else ""
        return f"{parsed.scheme}://host.docker.internal{port}"
    return url.replace("http://localhost", "http://127.0.0.1")


def is_ollama_running(host: Optional[str] = None) -> bool:
    """Checks if the Ollama daemon is reachable."""
    host = host or get_base_host()
    try:
        req = urllib.request.Request(f"{host}/api/tags", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_ollama_daemon() -> bool:
    """Attempts to start ollama serve in the background if not currently running."""
    if is_ollama_running():
        return True
    
    models_dir = get_ollama_models_dir()
    env = os.environ.copy()
    if models_dir:
        env["OLLAMA_MODELS"] = models_dir
    print(f"[Ollama Loader] Ollama daemon not running. Attempting to start background server...", flush=True)
    if models_dir:
        print(f"[Ollama Loader] Using models directory: {models_dir}", flush=True)

    try:
        # Start detached background process
        creationflags = 0
        if os.name == "nt":
            # CREATE_NO_WINDOW or DETACHED_PROCESS
            creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS

        subprocess.Popen(
            ["ollama", "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags
        )
        
        # Wait up to 10 seconds for Ollama to start responding
        for _ in range(20):
            time.sleep(0.5)
            if is_ollama_running():
                print("[Ollama Loader] Ollama daemon started successfully.", flush=True)
                return True
    except Exception as e:
        print(f"[Ollama Loader Warning] Could not auto-launch 'ollama serve': {e}", flush=True)

    return is_ollama_running()


def get_available_models(host: Optional[str] = None) -> List[str]:
    """Returns a list of model tags available in the local Ollama instance."""
    host = host or get_base_host()
    try:
        req = urllib.request.Request(f"{host}/api/tags", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return [m.get("name") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return []


def get_running_models(host: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return the models currently loaded by Ollama and their memory usage."""
    host = host or get_base_host()
    try:
        req = urllib.request.Request(f"{host}/api/ps", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("models", [])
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
        if normalized_model_name(name) == normalized and int(running.get("size") or 0) > 0:
            return running
    return None


def preload_model(model_name: str, host: Optional[str] = None) -> bool:
    """Warm up the model and keep it loaded using Ollama's automatic placement."""
    host = host or get_base_host()
    ctx_len = int(os.environ.get("OLLAMA_NUM_CTX", "4096"))
    payload = {
        "model": model_name,
        "keep_alive": -1,  # Keeps model resident for the process lifetime
        "options": {
            "num_ctx": ctx_len
        },
        "stream": False,
    }
    try:
        print(f"[Ollama Loader] Preloading '{model_name}' (keep_alive: Forever)...", flush=True)
        req = urllib.request.Request(
            f"{host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AgenticStoreLoader/1.0"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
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
    if get_loaded_model(target) is not None:
        return True

    if not is_ollama_running():
        if uses_host_ollama():
            print(f"[Ollama] Start Ollama on the host. Nova could not reach {get_base_host()}.", flush=True)
            return False
        if not start_ollama_daemon():
            print("\n" + "=" * 60, flush=True)
            print("  [WARNING] Ollama server is NOT running at http://127.0.0.1:11434", flush=True)
            print("  Please open a terminal and run:", flush=True)
            print("    ollama serve", flush=True)
            print("=" * 60 + "\n", flush=True)
            return False

    if target not in {normalized_model_name(name) for name in get_available_models()}:
        print(f"[Ollama] Configured local model '{target}' is not installed.", flush=True)
        return False
    return preload_model(target)


def unload_model_from_vram(model_name: str, host: Optional[str] = None) -> bool:
    """
    Send an unload request to Ollama with keep_alive=0 to release model memory.
    """
    host = host or get_base_host()
    payload = {
        "model": model_name,
        "keep_alive": 0
    }
    try:
        req = urllib.request.Request(
            f"{host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AgenticStoreLoader/1.0"}
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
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


