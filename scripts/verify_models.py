#!/usr/bin/env python3
"""DocAgent Model Storage and Ollama Server Verification Utility.

Audits model storage directories across local projects, checks Ollama daemon health,
lists available local models (Qwen, Gemma, Surya, Marker), and validates inference readiness.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def format_bytes(num_bytes: int) -> str:
    """Format bytes into human readable format."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:3.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


def get_dir_size(path: Path) -> int:
    """Calculate total size of directory in bytes."""
    total = 0
    if not path.exists():
        return 0
    for root, _, files in os.walk(path):
        for f in files:
            fp = Path(root) / f
            try:
                if not fp.is_symlink():
                    total += fp.stat().st_size
            except OSError:
                pass
    return total


def audit_storage() -> dict[str, Any]:
    """Audit unified model storage directories."""
    ollama_models = Path(os.getenv("OLLAMA_MODELS", Path.home() / ".ollama" / "models"))
    hf_cache = Path(os.getenv("HF_HOME", Path.home() / ".cache" / "huggingface"))
    datalab_cache_user = Path(os.getenv("DATALAB_CACHE_DIR", Path.home() / ".cache" / "datalab"))
    datalab_cache_lib = Path.home() / "Library" / "Caches" / "datalab"

    storage_report = {
        "ollama_models_dir": {
            "path": str(ollama_models),
            "exists": ollama_models.exists(),
            "size": format_bytes(get_dir_size(ollama_models)),
            "blobs_size": format_bytes(get_dir_size(ollama_models / "blobs")),
        },
        "huggingface_cache_dir": {
            "path": str(hf_cache),
            "exists": hf_cache.exists(),
            "size": format_bytes(get_dir_size(hf_cache)),
        },
        "datalab_cache_dir": {
            "path": str(datalab_cache_lib if datalab_cache_lib.exists() else datalab_cache_user),
            "exists": datalab_cache_lib.exists() or datalab_cache_user.exists(),
            "size": format_bytes(get_dir_size(datalab_cache_lib) + get_dir_size(datalab_cache_user)),
        },
    }
    return storage_report


def check_ollama(base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    """Check Ollama daemon status and enumerate models."""
    url = f"{base_url.rstrip('/')}/api/tags"
    start = time.perf_counter()
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            latency_ms = (time.perf_counter() - start) * 1000.0
            data = json.loads(resp.read().decode("utf-8"))
            models = data.get("models", [])
            return {
                "online": True,
                "latency_ms": latency_ms,
                "models": [
                    {
                        "name": m.get("name"),
                        "size": format_bytes(m.get("size", 0)),
                        "family": m.get("details", {}).get("family", ""),
                        "parameter_size": m.get("details", {}).get("parameter_size", ""),
                        "quantization": m.get("details", {}).get("quantization_level", ""),
                        "context_length": m.get("details", {}).get("context_length", 0),
                    }
                    for m in models
                ],
            }
    except Exception as e:
        return {
            "online": False,
            "error": str(e),
            "models": [],
        }


def test_inference(base_url: str, model: str) -> dict[str, Any]:
    """Perform quick test generation."""
    url = f"{base_url.rstrip('/')}/api/generate"
    start = time.perf_counter()
    payload = {
        "model": model,
        "prompt": "Respond with 'DocAgent Ready' in two words.",
        "stream": False,
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            duration_ms = (time.perf_counter() - start) * 1000.0
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "success": True,
                "response": data.get("response", "").strip(),
                "duration_ms": duration_ms,
                "eval_count": data.get("eval_count", 0),
            }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


def main() -> None:
    print("=" * 70)
    print("  DocAgent Unified Model Storage & Ollama Inference Verification")
    print("=" * 70)

    # 1. Audit storage
    print("\n[1] Centralized Model Storage Audit:")
    storage = audit_storage()
    for name, info in storage.items():
        status = "FOUND" if info["exists"] else "NOT FOUND"
        print(f"  • {name:22} : {status:9} | Size: {info['size']:>9} | Path: {info['path']}")

    # 2. Check Ollama
    base_url = os.getenv("DOCAGENT_OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    print(f"\n[2] Ollama Inference Server Check ({base_url}):")
    ollama_status = check_ollama(base_url)

    if not ollama_status["online"]:
        print(f"  ⚠️ Ollama server is offline or unreachable from current sandbox: {ollama_status.get('error')}")
        print("     (Note: Loopback HTTP access may require BypassSandbox or local daemon startup)")
    else:
        print(f"  ✔ Ollama daemon online (latency: {ollama_status['latency_ms']:.1f}ms)")
        print("\n  Available Models in Ollama:")
        for m in ollama_status["models"]:
            print(
                f"   - {m['name']:<28} | Size: {m['size']:>8} | Param: {m['parameter_size']:>5} | "
                f"Quant: {m['quantization']:<7} | Context: {m['context_length']}"
            )

        # 3. Test Inferences
        test_models = ["qwen2.5:7b-instruct", "gemma3:4b"]
        print("\n[3] Model Inference Latency & Functional Verification:")
        for model_name in test_models:
            print(f"  Testing '{model_name}'...", end=" ", flush=True)
            res = test_inference(base_url, model_name)
            if res["success"]:
                print(f"✔ Success ({res['duration_ms']:.1f}ms) -> \"{res['response']}\"")
            else:
                print(f"❌ Failed: {res.get('error')}")

    # 4. Model Registry & Profile Lifecycle Verification
    print("\n[4] Model Registry & Profile Architecture Verification:")
    try:
        from docagent.models.registry.registry import ModelRegistry
        from docagent.models.gateway.resource_manager import ResourceManager

        reg = ModelRegistry()
        reg.load_from_yaml(Path("config/models/registry.yaml"))
        active_prof = reg.get_active_profile()
        print(f"  ✔ ModelRegistry loaded with {len(reg.list_models())} models")
        print(f"  ✔ Active Profile: '{active_prof.profile_id if active_prof else 'None'}'")
        print(f"  ✔ Primary Active LLM: '{active_prof.primary_llm if active_prof else 'None'}'")
        profiles = [p.profile_id for p in reg.list_profiles()]
        print(f"  ✔ Available Profiles: {profiles}")

        # Test alias resolution
        canon = reg.resolve_alias("qwen-7b")
        print(f"  ✔ Model Alias Resolution: 'qwen-7b' -> '{canon}'")

        # Test resource policy
        rm = ResourceManager.from_yaml("config/resources/resource_policy.yaml")
        print(f"  ✔ Resource Policy: max_concurrent_requests={rm.max_concurrent_requests}, max_vram={rm.max_memory_threshold_mb}MB")
    except Exception as e:
        print(f"  ❌ Model Registry verification failed: {e}")

    print("\n" + "=" * 70)
    print("  Verification Complete: Local models and configuration verified.")
    print("=" * 70)


if __name__ == "__main__":
    main()
