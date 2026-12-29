import os
import json
import time
import subprocess
import urllib.request
import urllib.error
from typing import Optional, Dict, Any, List
from urllib.parse import urlparse

# Defaults inherited if Nova starts a local Ollama daemon.
os.environ.setdefault("OLLAMA_MAX_LOADED_MODELS", "1")
os.environ.setdefault("OLLAMA_NUM_PARALLEL", "1")
os.environ.setdefault("OLLAMA_MAX_QUEUE", "32")

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def configured_device() -> str:
    device = os.getenv("OLLAMA_DEVICE", "gpu").strip().lower()
    if device not in {"cpu", "gpu"}:
        raise RuntimeError("OLLAMA_DEVICE must be cpu or gpu.")
    return device


def model_options() -> dict[str, int]:
    options = {"num_ctx": int(os.getenv("OLLAMA_NUM_CTX", "4096"))}
    if configured_device() == "cpu":
        options["num_gpu"] = 0
        options["num_thread"] = int(os.getenv("NOVA_OLLAMA_CPU_THREADS", "2"))
    return options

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


def get_base_host() -> str:
    """Returns the base HTTP URL for Ollama (default http://127.0.0.1:11434)."""
    url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/").removesuffix("/v1")
    parsed = urlparse(url)
    loopback = parsed.scheme in {"http", "https"} and parsed.hostname in LOOPBACK_HOSTS
    compose = url == "http://ollama:11434" and configured_device() == "cpu"
    if not (loopback or compose) or parsed.username is not None or parsed.path or parsed.query or parsed.fragment:
        raise RuntimeError("Only loopback or the private CPU-mode Docker service ollama:11434 is permitted.")
    return url.rstrip("/").replace("http://localhost", "http://127.0.0.1")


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
    if urlparse(get_base_host()).hostname not in LOOPBACK_HOSTS:
        return False
    
    models_dir = get_ollama_models_dir()
    env = os.environ.copy()
    if models_dir:
        env["OLLAMA_MODELS"] = models_dir
    env["OLLAMA_NUM_GPU"] = "0" if configured_device() == "cpu" else "-1"
    env["OLLAMA_GPU_OVERHEAD"] = "0"
    env["OLLAMA_MAX_LOADED_MODELS"] = "1"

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


def get_running_vram_models(host: Optional[str] = None) -> List[Dict[str, Any]]:
    """Returns currently loaded models and their VRAM residency from /api/ps."""
    host = host or get_base_host()
    try:
        req = urllib.request.Request(f"{host}/api/ps", headers={"User-Agent": "AgenticStoreLoader/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("models", [])
    except Exception:
        return []


def get_loaded_model(model_name: str, host: Optional[str] = None) -> Dict[str, Any]:
    normalized = model_name if ":" in model_name else f"{model_name}:latest"
    return next((item for item in get_running_vram_models(host)
                 if (item.get("name") or item.get("model")) == normalized), {})


def model_uses_device(loaded: Dict[str, Any], device: str) -> bool:
    size = int(loaded.get("size") or 0)
    vram = loaded.get("size_vram")
    return size > 0 and vram is not None and (int(vram) == 0 if device == "cpu" else int(vram) >= size)


def model_is_ready(model_name: str, host: Optional[str] = None) -> bool:
    return model_uses_device(get_loaded_model(model_name, host), configured_device())


def preload_model(model_name: str, host: Optional[str] = None) -> bool:
    """Warm up the exact model and verify its placement through /api/ps."""
    host = host or get_base_host()
    device = configured_device()
    payload = {
        "model": model_name,
        "keep_alive": -1,  # Keeps model resident for the process lifetime
        "options": model_options(),
        "stream": False,
    }
    try:
        print(f"[Ollama Loader] Preloading '{model_name}' on {device.upper()}...", flush=True)
        req = urllib.request.Request(
            f"{host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AgenticStoreLoader/1.0"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            if resp.status == 200:
                if model_is_ready(model_name, host):
                    print(f"[Ollama] {model_name}: 100% {device.upper()} verified.", flush=True)
                    return True
                unload_model(model_name, host)
                print(f"[Ollama] {model_name}: CPU/GPU placement did not match {device.upper()} mode.", flush=True)
                return False
    except urllib.error.HTTPError as e:
        print(f"[Ollama Loader Warning] Preload request returned HTTP {e.code}: {e.reason}", flush=True)
    except Exception as e:
        print(f"[Ollama Loader Warning] Failed to preload '{model_name}': {e}", flush=True)
    return False


def ensure_ollama_ready(preferred_model: Optional[str] = None) -> bool:
    """Start or connect to Ollama and verify the configured local model."""
    configured_device()
    if not is_ollama_running() and not start_ollama_daemon():
        print(f"[Ollama] Server is unavailable at {get_base_host()}.", flush=True)
        return False

    target = preferred_model or os.getenv("OLLAMA_MODEL", "qwen3:0.6b")
    normalized = target if ":" in target else f"{target}:latest"
    if normalized not in get_available_models() or "cloud" in normalized.lower():
        print(f"[Ollama] Configured local model '{normalized}' is not installed. No alternate model will be loaded.", flush=True)
        return False
    return model_is_ready(normalized) or preload_model(normalized)


def unload_model(model_name: str, host: Optional[str] = None) -> bool:
    """
    Sends an unload request to Ollama with keep_alive=0 to release model memory.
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
    Queries all currently loaded models in Ollama and frees all GPU VRAM.
    Fast and safe: only queries active VRAM models.
    """
    try:
        host = host or get_base_host()
        if not is_ollama_running(host):
            return

        running = get_running_vram_models(host)
        if not running:
            return

        for m in running:
            name = m.get("name") or m.get("model")
            if name:
                unload_model(name, host)

        time.sleep(0.1)
        remaining = get_running_vram_models(host)
        if not remaining:
            print("[Ollama Loader] Model unloaded. GPU VRAM successfully released (0 MB in use).", flush=True)
        else:
            for rem in remaining:
                r_name = rem.get("name") or rem.get("model")
                if r_name:
                    unload_model(r_name, host)
    except BaseException:
        pass


