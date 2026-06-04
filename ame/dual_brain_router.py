#!/usr/bin/env python3
"""
dual_brain_router.py — Routeur Dual Brain v1 (Lucy/Yoko spec).
Décide avant inference quel modèle utiliser, zéro coût de classification.

Décisions basées sur:
  1. Complexité (keywords-based, pas d'appel LLM)
  2. Volume de tokens estimé
  3. VRAM libre (nvidia-smi temps réel)
  4. Modèles déjà chargés (ollama ps — évite reload latency)

Usage:
    from dual_brain_router import router
    decision = router.decide(task="analyse architecture", ctx_tokens=5000)
    # → {"model": "qwe", "type": "local", "reason": "...", "cost": 0}

Architecture:
    ┌─ tokens > 32000 → API (DeepSeek/Hermes)
    ├─ complexité haute (analyse, plan, archi) → qwe
    ├─ complexité moyenne (implémente, test) → qwen3:8b
    └─ complexité basse (dis bonjour, list, status) → qwen3:8b
"""

import subprocess
import re
import shlex
from datetime import datetime


# ── Model Registry ─────────────────────────────────────────
# Modèles que Horta a installés. Ordre = priorité d'usage.
MODELS = [
    {
        "name": "qwen3:8b",
        "type": "local",
        "vram_gb": 5.2,
        "ctx_max": 40960,
        "quality": "good",
        "speed": "fast",
        "params": "8B",
        "tags": ["light", "execution", "simple"],
    },
    {
        "name": "gemma4:e2b",
        "type": "local",
        "vram_gb": 5.0,
        "ctx_max": 131072,
        "quality": "low",
        "speed": "fastest",
        "params": "2B",
        "tags": ["micro", "quick"],
    },
    {
        "name": "qwen2.5-coder:14b",
        "type": "local",
        "vram_gb": 9.0,
        "ctx_max": 32768,
        "quality": "very_good",
        "speed": "medium",
        "params": "14B",
        "tags": ["coder", "precise"],
    },
    {
        "name": "qwe",
        "type": "local",
        "vram_gb": 17.0,
        "ctx_max": 32000,
        "quality": "excellent",
        "speed": "slow",
        "params": "27.8B",
        "tags": ["heavy", "analysis", "planning"],
    },
    {
        "name": "deepseek-chat",
        "type": "api",
        "vram_gb": 0,
        "ctx_max": 1000000,
        "quality": "excellent",
        "speed": "fast",
        "params": "API",
        "tags": ["fallback", "overflow"],
    },
]

# Index par nom pour lookup rapide
MODELS_BY_NAME = {m["name"]: m for m in MODELS}

# ── Complexity Keywords (zero-cost classification) ─────────
# Détection par mots-clés — pas d'appel LLM pour décider le modèle
COMPLEXITY_HIGH = {
    "plan", "architecture", "refactor", "analyse", "research",
    "review", "decision", "debug", "conception", "design",
    "strategie", "architecture", "pipeline", "refactoring",
}

COMPLEXITY_MEDIUM = {
    "implémenter", "test", "api", "module", "fonction",
    "ecrire", "créer", "modifier", "config", "integration",
    "implement", "write", "create", "build", "feature",
    "generate", "script", "middleware", "route",
}

COMPLEXITY_LOW = {
    "typo", "rename", "reformuler", "list", "status",
    "help", "echo", "ls", "cat", "dis", "bonjour",
    "hello", "ping", "check", "affiche", "montre",
}

# ── Routes par complexité (première dispo = gagnante) ──────
ROUTES = {
    "high":   ["qwe", "deepseek-chat"],
    "medium": ["qwen3:8b", "qwe"],
    "low":    ["qwen3:8b", "gemma4:e2b"],
}


# ── Helpers ────────────────────────────────────────────────

def _run(cmd: str, timeout: int = 5) -> str:
    """Run shell command safely, return stdout stripped."""
    try:
        r = subprocess.run(
            shlex.split(cmd),
            capture_output=True, text=True, timeout=timeout
        )
        return r.stdout.strip()
    except Exception:
        return ""


def get_vram_free_gb() -> float:
    """
    VRAM libre via nvidia-smi.
    Retourne 0 si NVidia indisponible.
    """
    out = _run("nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits")
    if out:
        try:
            free_mb = int(out.split("\n")[0].strip())
            return free_mb / 1024
        except (ValueError, IndexError):
            pass
    return 0.0


def get_loaded_models() -> set:
    """
    Modèles actuellement chargés en VRAM via ollama ps.
    Évite le reload latency (5-15s).
    Retourne les noms sans tag (ex: 'qwe' au lieu de 'qwe:latest').
    """
    out = _run("ollama ps")
    if not out:
        return set()
    loaded = set()
    for line in out.split("\n")[1:]:  # skip header
        parts = line.split()
        if parts:
            name = parts[0]
            # Stripper le tag :latest, :q4_K_M etc pour match registry
            if ":" in name:
                base, tag = name.rsplit(":", 1)
                # Si le tag est 'latest' ou un quant, garder le base
                if tag in ("latest",) or any(q in tag for q in ("q4", "q8", "q3", "Q4", "Q8")):
                    name = base
            loaded.add(name)
    return loaded


def estimate_tokens(text: str) -> int:
    """Estimation grossière: ~4 chars/token (code), ~5 (texte)."""
    if not text:
        return 0
    # Détection code vs texte basique
    code_chars = sum(1 for c in text if c in "{}[]();:=<>+-*/&|!@#$%^")
    ratio = code_chars / max(len(text), 1)
    if ratio > 0.1:
        return len(text) // 4  # code
    return len(text) // 5     # texte


def detect_complexity(task: str) -> str:
    """Keywords-based, zéro inference."""
    words = set(re.findall(r"[a-zéèêëàâäùûüôöîïç]+", task.lower()))
    if words & COMPLEXITY_HIGH:
        return "high"
    if words & COMPLEXITY_MEDIUM:
        return "medium"
    if words & COMPLEXITY_LOW:
        return "low"
    # Par défaut: medium (safe)
    return "medium"


def unload_unused_models(keep: list = None) -> list:
    """
    Décharge les modèles non nécessaires.
    Appelé entre tâches lourdes pour libérer VRAM.
    """
    if keep is None:
        keep = ["all-minilm:l6-v2"]
    loaded = get_loaded_models()
    unloaded = []
    for model in loaded:
        if model not in keep:
            _run(f"ollama stop {model}", timeout=10)
            unloaded.append(model)
    return unloaded


# ── Router Core ────────────────────────────────────────────

class DualBrainRouter:
    """Routeur principal: décide quel modèle utiliser."""

    def __init__(self):
        self._log = []
        self._cache = {}  # cache léger: loaded_models refresh toutes les 30s

    def _log_decision(self, decision: dict):
        self._log.append({
            **decision,
            "timestamp": datetime.now().isoformat(),
        })
        if len(self._log) > 100:
            self._log = self._log[-50:]

    def decide(
        self,
        task: str = "",
        ctx_tokens: int = 0,
        full_prompt: str = "",
        force_local: bool = False,
        force_model: str = None,
    ) -> dict:
        """
        Point d'entrée unique. Retourne une décision.

        Args:
            task: description courte de la tâche (pour analyse complexité)
            ctx_tokens: taille déjà estimée (si 0, auto-estime depuis full_prompt)
            full_prompt: texte complet pour estimation si ctx_tokens=0
            force_local: True → ignore API, reste sur local
            force_model: nom exact du modèle à utiliser (outrepasse tout)

        Returns:
            dict avec: model, type, provider, cost_estimate, reason, vram_used
        """
        # Force un modèle spécifique
        if force_model and force_model in MODELS_BY_NAME:
            m = MODELS_BY_NAME[force_model]
            decision = {
                "model": m["name"],
                "type": m["type"],
                "provider": "ollama" if m["type"] == "local" else "deepseek",
                "quality": m["quality"],
                "speed": m["speed"],
                "cost_estimate": 0 if m["type"] == "local" else "payant",
                "reason": f"forcé: {force_model}",
                "vram_gb": m["vram_gb"],
                "ctx_max": m["ctx_max"],
            }
            self._log_decision(decision)
            return decision

        # Estimer tokens si pas fourni
        if ctx_tokens <= 0 and full_prompt:
            ctx_tokens = estimate_tokens(full_prompt)
        elif ctx_tokens <= 0:
            ctx_tokens = 0

        # Détecter complexité
        complexity = detect_complexity(task)
        route = ROUTES.get(complexity, ROUTES["medium"])
        vram_free = get_vram_free_gb()
        loaded = get_loaded_models()

        # 1. Vérifier overflow → API direct (seuil 32K)
        OVERFLOW_THRESHOLD = 32000
        if not force_local and ctx_tokens > OVERFLOW_THRESHOLD:
            m = MODELS_BY_NAME["deepseek-chat"]
            decision = {
                "model": m["name"],
                "type": "api",
                "provider": "deepseek",
                "quality": m["quality"],
                "speed": m["speed"],
                "cost_estimate": "payant",
                "reason": f"contexte {ctx_tokens}t > seuil {OVERFLOW_THRESHOLD}t → API",
                "ctx_tokens": ctx_tokens,
                "vram_gb": 0,
                "ctx_max": m["ctx_max"],
                "complexity": complexity,
            }
            self._log_decision(decision)
            return decision

        # 2. Parcourir la route: déjà chargé > fenêtre OK > VRAM dispo > fallback
        for model_name in route:
            m = MODELS_BY_NAME[model_name]
            if m["type"] == "api":
                if not force_local:
                    decision = {
                        **self._build_decision(m, complexity, ctx_tokens),
                        "reason": f"{complexity}: fallback API ({m['name']})",
                    }
                    self._log_decision(decision)
                    return decision
                continue  # skip API si force_local

            # Vérifier fenêtre de contexte du modèle
            if ctx_tokens > m["ctx_max"]:
                continue  # ce modèle peut pas tenir le contexte

            # Déjà chargé → priorité absolue
            if m["name"] in loaded:
                decision = {
                    **self._build_decision(m, complexity, ctx_tokens),
                    "reason": f"{complexity}: {m['name']} déjà chargé",
                    "already_loaded": True,
                }
                self._log_decision(decision)
                return decision

            # Pas besoin de check VRAM: Ollama gère le swap automatiquement
            decision = {
                **self._build_decision(m, complexity, ctx_tokens),
                "reason": f"{complexity}: {m['name']} ({m['params']}, {m['vram_gb']}GB)",
                "already_loaded": False,
            }
            self._log_decision(decision)
            return decision

        # 3. Fallback ultime: même si rien ne passe, prendre le premier local
        for model_name in route:
            m = MODELS_BY_NAME[model_name]
            if m["type"] == "local":
                decision = {
                    **self._build_decision(m, complexity, ctx_tokens),
                    "reason": f"{complexity}: fallback dernier recours ({m['name']})",
                    "vram_warning": f"VRAM libre={vram_free:.1f}GB, besoin~{m['vram_gb']}GB",
                }
                self._log_decision(decision)
                return decision

        # 4. Nothing works → API
        m = MODELS_BY_NAME["deepseek-chat"]
        decision = {
            **self._build_decision(m, complexity, ctx_tokens),
            "reason": "aucun modèle local disponible",
        }
        self._log_decision(decision)
        return decision

    def _build_decision(self, model: dict, complexity: str, ctx_tokens: int) -> dict:
        return {
            "model": model["name"],
            "type": model["type"],
            "provider": "ollama" if model["type"] == "local" else "deepseek",
            "quality": model["quality"],
            "speed": model["speed"],
            "cost_estimate": 0 if model["type"] == "local" else "payant",
            "vram_gb": model["vram_gb"],
            "ctx_max": model["ctx_max"],
            "params": model["params"],
            "ctx_tokens": ctx_tokens,
            "complexity": complexity,
            "timestamp": datetime.now().isoformat(),
        }

    def log(self, n: int = 10) -> list:
        """Dernières N décisions."""
        return self._log[-n:] if self._log else []

    def quick_status(self) -> dict:
        """État actuel: VRAM, loaded, dernier décision."""
        return {
            "vram_free_gb": round(get_vram_free_gb(), 1),
            "loaded_models": list(get_loaded_models()),
            "decisions_logged": len(self._log),
            "last_decision": self._log[-1] if self._log else None,
        }


# ── Singleton ──────────────────────────────────────────────
router = DualBrainRouter()


# ── CLI / Tests ────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    print("═" * 60)
    print("  DUAL BRAIN ROUTER v1 — Diagnostics")
    print("═" * 60)

    # État actuel
    status = router.quick_status()
    print(f"\n  VRAM libre:  {status['vram_free_gb']}GB")
    print(f"  Chargés:     {status['loaded_models'] or '(rien)'}")
    print()

    # Tests
    tests = [
        ("dis bonjour", 10, "low"),
        ("list des fichiers", 50, "low"),
        ("implémenter la fonction login", 3000, "medium"),
        ("test unitaire pour l'API", 2000, "medium"),
        ("analyse architecture du pipeline", 5000, "high"),
        ("plan: refactor du module core", 8000, "high"),
        ("debug crash serveur", 15000, "high"),
        ("gros contexte overflow", 300000, "high"),  # overflow → API
    ]

    print(f"  {'Tâche':35s} {'→ Modèle':25s} {'Coût':8s} {'Raison'}")
    print("  " + "-" * 90)

    for task, ctx, expected_cplx in tests:
        d = router.decide(task=task, ctx_tokens=ctx)
        cplx = detect_complexity(task)
        icon = {
            "low": "🟢",
            "medium": "🟠",
            "high": "🔴",
        }.get(cplx, "⚪")
        cost = "0€" if d["cost_estimate"] == 0 else d["cost_estimate"]
        print(f"  {icon} {task[:33]:33s} → {d['model'][:23]:23s} {cost:6s}  {d['reason'][:35]}")

    print()
    print("═" * 60)
    print("  Pour intégrer: from dual_brain_router import router")
    print("═" * 60)
