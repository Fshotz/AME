#!/usr/bin/env python3
"""
auto_model.py — Point d'entrée unique pour tout appel LLM dans AME.
Route automatiquement vers le bon modèle via DualBrain router.

Usage:
    from auto_model import complete
    
    # Automatique : route selon complexité/volume
    reponse = complete(
        task="analyse architecture",
        prompt="Analyse ce code: ..."
    )
    
    # Forcer un modèle spécifique
    reponse = complete(
        task="dis bonjour",
        prompt="Dis bonjour",
        force_model="qwen3:8b"
    )

Intégré au boot via Scheduler.py.
"""

import os, sys, json, subprocess, shlex
import requests
from pathlib import Path

# Chemin projet
PROJ = Path("/home/horta/AME_Project")
sys.path.insert(0, str(PROJ))

from dual_brain_router import router

# ── Configuration ───────────────────────────────────────────
OLLAMA_URL = "http://localhost:11434/v1/chat/completions"
DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"

# Lecture clé DeepSeek depuis config Hermes
DEEPSEEK_KEY = ""
_cfg_path = Path.home() / ".hermes" / "config.yaml"
if _cfg_path.exists():
    try:
        import yaml
        with open(_cfg_path) as f:
            _cfg = yaml.safe_load(f)
        DEEPSEEK_KEY = _cfg.get("model", {}).get("api_key", "")
        # override url from config
        _ds_url = _cfg.get("model", {}).get("base_url", "")
        if _ds_url:
            DEEPSEEK_URL = _ds_url.rstrip("/") + "/chat/completions"
    except Exception:
        pass


# ── Appels modèles ──────────────────────────────────────────

def _ollama(model: str, messages: list, system: str = None,
            ctx_max: int = None, temperature: float = 0.7) -> dict:
    """Appelle un modèle via Ollama API."""
    if system:
        messages = [{"role": "system", "content": system}] + messages

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if ctx_max:
        payload["options"] = {"num_ctx": ctx_max}

    try:
        r = requests.post(OLLAMA_URL, json=payload, timeout=120)
        r.raise_for_status()
        data = r.json()
        return {
            "success": True,
            "response": data["choices"][0]["message"]["content"],
            "model": model,
            "provider": "ollama",
            "usage": data.get("usage", {}),
        }
    except Exception as e:
        return {"success": False, "error": str(e), "model": model}


def _deepseek(messages: list, system: str = None,
              temperature: float = 0.7) -> dict:
    """Appelle DeepSeek API."""
    if not DEEPSEEK_KEY:
        return {"success": False, "error": "Aucune clé DeepSeek configurée"}

    if system:
        messages = [{"role": "system", "content": system}] + messages

    headers = {
        "Authorization": f"Bearer {DEEPSEEK_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "deepseek-chat",
        "messages": messages,
        "temperature": temperature,
        "stream": False,
        "max_tokens": 8192,
    }

    try:
        r = requests.post(DEEPSEEK_URL, json=payload, headers=headers, timeout=300)
        r.raise_for_status()
        data = r.json()
        return {
            "success": True,
            "response": data["choices"][0]["message"]["content"],
            "model": "deepseek-chat",
            "provider": "deepseek",
            "usage": data.get("usage", {}),
        }
    except Exception as e:
        return {"success": False, "error": str(e), "model": "deepseek"}


# ── Interface publique ──────────────────────────────────────

def complete(
    task: str = "",
    prompt: str = "",
    system: str = None,
    ctx_tokens: int = 0,
    force_model: str = None,
    force_local: bool = False,
    temperature: float = 0.7,
) -> dict:
    """
    Point d'entrée UNIQUE: route vers le bon modèle automatiquement.

    Args:
        task: description courte (pour analyse complexité)
        prompt: le prompt à envoyer
        system: instructions système optionnelles
        ctx_tokens: taille estimée (auto si 0)
        force_model: forcer un modèle spécifique (outrepasse le routeur)
        force_local: rester sur local, pas d'API
        temperature: créativité (0-1)

    Returns:
        {"success": bool, "response": str, "model": str,
         "provider": str, "usage": dict, "decision": dict}
    """
    # 1. Décider le modèle
    decision = router.decide(
        task=task,
        ctx_tokens=ctx_tokens,
        full_prompt=prompt,
        force_local=force_local,
        force_model=force_model,
    )

    # 2. Exécuter
    messages = [{"role": "user", "content": prompt}]

    if decision["type"] == "local":
        result = _ollama(
            model=decision["model"],
            messages=messages,
            system=system,
            ctx_max=decision.get("ctx_max"),
            temperature=temperature,
        )
        # Fallback: si local échoue → API
        if not result["success"] and not force_local:
            fallback = router.decide(task=task, ctx_tokens=ctx_tokens,
                                     full_prompt=prompt, force_local=False)
            if fallback["type"] == "api":
                result = _deepseek(messages=messages, system=system,
                                   temperature=temperature)
                result["fallback"] = True
                result["fallback_reason"] = f"local failed: {result.get('error')}"
            decision = fallback
    else:
        result = _deepseek(messages=messages, system=system,
                           temperature=temperature)

    result["decision"] = decision
    return result


def stream_complete(task: str = "", prompt: str = "", system: str = None,
                    ctx_tokens: int = 0):
    """Version streaming (pour usage interactif)."""
    decision = router.decide(task=task, ctx_tokens=ctx_tokens, full_prompt=prompt)
    
    if decision["type"] == "local":
        # Ollama streaming
        import requests as req
        messages = [{"role": "user", "content": prompt}]
        if system:
            messages = [{"role": "system", "content": system}] + messages
        
        payload = {
            "model": decision["model"],
            "messages": messages,
            "stream": True,
        }
        if decision.get("ctx_max"):
            payload["options"] = {"num_ctx": decision["ctx_max"]}
        
        with req.post(OLLAMA_URL, json=payload, stream=True, timeout=120) as r:
            for line in r.iter_lines():
                if line:
                    try:
                        data = json.loads(line)
                        if "choices" in data and data["choices"]:
                            delta = data["choices"][0].get("delta", {}).get("content", "")
                            if delta:
                                yield delta
                    except json.JSONDecodeError:
                        continue
    else:
        yield complete(task=task, prompt=prompt, system=system,
                       ctx_tokens=ctx_tokens).get("response", "")


def quick(task: str, prompt: str) -> str:
    """Raccourci: retourne juste le texte de la réponse."""
    return complete(task=task, prompt=prompt).get("response", "")


# ── CLI ─────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Auto Model — LLM router AME")
    parser.add_argument("task", help="Description de la tâche")
    parser.add_argument("prompt", nargs="?", default="", help="Prompt à envoyer")
    parser.add_argument("--stdin", "-i", action="store_true",
                        help="Lire le prompt depuis stdin")
    parser.add_argument("--force-model", "-m", help="Forcer un modèle")
    parser.add_argument("--force-local", "-l", action="store_true",
                        help="Rester sur local, pas d'API")
    parser.add_argument("--stream", "-s", action="store_true",
                        help="Mode streaming")
    parser.add_argument("--ctx", type=int, default=0, help="Taille contexte estimée")
    
    args = parser.parse_args()
    
    if args.stdin:
        args.prompt = sys.stdin.read()
    
    if not args.prompt:
        print("Usage: python3 auto_model.py \"tâche\" \"prompt\"")
        print("   ou: echo \"prompt\" | python3 auto_model.py \"tâche\" --stdin")
        sys.exit(1)
    
    if args.stream:
        for chunk in stream_complete(task=args.task, prompt=args.prompt,
                                      ctx_tokens=args.ctx):
            print(chunk, end="", flush=True)
        print()
    else:
        result = complete(
            task=args.task,
            prompt=args.prompt,
            force_model=args.force_model,
            force_local=args.force_local,
            ctx_tokens=args.ctx,
        )
        
        if result["success"]:
            print(result["response"])
        else:
            print(f"ERREUR: {result.get('error', 'inconnue')}", file=sys.stderr)
            sys.exit(1)
        
        # Infos debug sur stderr
        dec = result.get("decision", {})
        cost = "0€" if dec.get("cost_estimate") == 0 else "PAYANT"
        print(f"\n── [{dec.get('model','?')} | {dec.get('provider','?')} | {cost}] ──",
              file=sys.stderr)
