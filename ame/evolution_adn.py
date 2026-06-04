#!/usr/bin/env python3
"""
evolution_adn.py — Digestion d'échecs + double mémoire succès/échecs.

Complète evolution_personnalite.py en ajoutant la mémoire d'échec.
Zéro modification des fichiers existants — module plug-in pur.

USAGE:
    from evolution_adn import DigestionADN
    d = DigestionADN()
    d.digest_failure(
        atom_id="uuid...",
        context="Tentative de compression ratio 30x sur data massive",
        error="Perte d'information structurelle détectée",
        severity=0.7
    )
    d.evolve()  # Ajuste genome + genome_echecs
"""
import json
from datetime import datetime
from pathlib import Path

ADN_PATH = Path("/home/horta/AME_Project/adn_weights.json")

# Branches ADN — miroir des profils existants + nouvelles branches
BRANCHES = [
    "strategist",    # Prudence, précision, conservatisme
    "pioneer",       # Risque, innovation, exploration
    "compression",   # Compression/ratio conservation
    "context",       # Gestion contexte/tokens
    "decision",      # Qualité décision routing/modèle
]


class DigestionADN:
    """Double mémoire succès/échecs avec digestion progressive."""

    def __init__(self):
        self._load()
        self._ensure_genomes()

    # ──── Chargement / sauvegarde ────

    def _load(self):
        if ADN_PATH.exists():
            with open(ADN_PATH, 'r') as f:
                self.adn = json.load(f)
        else:
            self.adn = {
                "strategist": {},
                "pioneer": {},
                "history": [],
            }

    def _save(self):
        with open(ADN_PATH, 'w') as f:
            json.dump(self.adn, f, indent=2, ensure_ascii=False)

    def _ensure_genomes(self):
        """Initialise genome et genome_echecs si absents."""
        if "genome" not in self.adn:
            self.adn["genome"] = {}
            for b in BRANCHES:
                self.adn["genome"][b] = {
                    "success_patterns": [],
                    "avg_score": 0.5,
                    "sample_count": 0,
                }
        if "genome_echecs" not in self.adn:
            self.adn["genome_echecs"] = {}
            for b in BRANCHES:
                self.adn["genome_echecs"][b] = {
                    "failure_situations": [],
                    "avg_severity": 0.5,
                    "sample_count": 0,
                    "learned_avoidance": [],
                }
            self._save()

    # ──── Digestion d'échec ────

    def digest_failure(self, atom_id: str, context: str, error: str,
                       severity: float = 0.5, branch: str = None) -> dict:
        """
        Digère un échec et extrait des patterns d'évitement.

        Args:
            atom_id: UUID de l'atome/événement
            context: Situation (pourquoi c'était tenté)
            error: Ce qui a mal tourné
            severity: 0.0-1.0 gravité
            branch: Branche concernée (None = détection auto)

        Returns:
            dict avec résumé de la digestion
        """
        detected_branch = self._auto_detect_branch(context, branch)

        failure_entry = {
            "atom_id": atom_id,
            "at": datetime.now().isoformat(),
            "context": context,
            "error": error,
            "severity": round(severity, 2),
            "branch": detected_branch,
        }

        # Stocker dans genome_echecs
        ge = self.adn["genome_echecs"][detected_branch]

        # Ajouter à la file des situations
        ge["failure_situations"].append(failure_entry)

        # Garder max 50 situations par branche
        if len(ge["failure_situations"]) > 50:
            ge["failure_situations"] = ge["failure_situations"][-50:]

        # Mettre à jour la moyenne de sévérité
        count = ge["sample_count"] + 1
        old_avg = ge.get("avg_severity", 0.5)
        total = old_avg * ge["sample_count"] + severity
        ge["avg_severity"] = round(total / count, 3)
        ge["sample_count"] = count

        # Extraire pattern d'évitement (keyword-based, zero LLM call)
        avoidance = self._extract_avoidance(context, error)
        if avoidance:
            ge["learned_avoidance"] = ge.get("learned_avoidance", [])
            # Éviter doublons
            existing = {a["pattern"] for a in ge["learned_avoidance"]}
            if avoidance["pattern"] not in existing:
                ge["learned_avoidance"].append(avoidance)
                # Garder max 30 patterns d'évitement
                if len(ge["learned_avoidance"]) > 30:
                    ge["learned_avoidance"] = ge["learned_avoidance"][-30:]

        # Loguer dans l'historique global
        hist_entry = {
            "at": datetime.now().isoformat(),
            "type": "simulation_failure",
            "score": -severity,
            "target": detected_branch,
        }
        self.adn["history"].append(hist_entry)
        if len(self.adn["history"]) > 200:
            self.adn["history"] = self.adn["history"][-200:]

        self._save()

        return {
            "status": "digested",
            "branch": detected_branch,
            "severity": severity,
            "avoidance_learned": bool(avoidance),
            "total_failures_branch": ge["sample_count"],
        }

    # ──── Détection automatique branche ────

    def _auto_detect_branch(self, task: str, explicit_branch: str = None) -> str:
        """Zéro LLM call — keyword matching simple."""
        if explicit_branch and explicit_branch in BRANCHES:
            return explicit_branch

        task_lower = task.lower()

        if any(k in task_lower for k in ["compress", "ratio", "token", "size"]):
            return "compression"
        if any(k in task_lower for k in ["context", "memory", "overflow", "window"]):
            return "context"
        if any(k in task_lower for k in ["rout", "model", "decision", "choice", "strategie"]):
            return "decision"
        if any(k in task_lower for k in ["risk", "prudent", "safe", "conserv"]):
            return "strategist"
        # Default
        return "pioneer"

    # ──── Extraction pattern d'évitement ────

    def _extract_avoidance(self, context: str, error: str) -> dict:
        """
        Extraît un pattern d'évitement heuristique.
        Pas d'appel LLM — règles de base.
        """
        # Pattern 1: si l'erreur mentionne une capacité dépassée
        if any(k in error.lower() for k in ["dépassé", "trop", "limite", "limit", "overflow"]):
            return {
                "pattern": f"éviter_{context[:40].replace(' ', '_')}",
                "trigger": context[:60],
                "severity_threshold": 0.7,
                "learned": datetime.now().isoformat(),
            }
        # Pattern 2: si contexte est trop ambitieux
        if any(k in context.lower() for k in ["massif", "gros", "large", "30x", "50x"]):
            return {
                "pattern": "éviter_ambition_excessive",
                "trigger": context[:60],
                "severity_threshold": 0.6,
                "learned": datetime.now().isoformat(),
            }
        return None

    # ──── Évolution (appariement succès/échec) ────

    def evolve(self) -> dict:
        """
        Fait évoluer les poids ADN en croisant genome et genome_echecs.
        Un pattern réussi avec beaucoup d'échecs → pénalisé.
        Un pattern réussi avec peu d'échecs → renforcé.
        """
        adjustments = {}

        for branch in BRANCHES:
            g = self.adn["genome"].get(branch, {})
            ge = self.adn["genome_echecs"].get(branch, {})

            success_score = g.get("avg_score", 0.5)
            failure_count = ge.get("sample_count", 0)
            failure_severity = ge.get("avg_severity", 0.5)

            # Score ajusté = succès - pénalité échec
            # Plus d'échecs graves = plus de réduction
            effective_score = success_score - (failure_count * failure_severity * 0.1)

            if branch in ("strategist", "pioneer"):
                profile = self.adn.get(branch, {})
                old_weight = profile.get("weight", 0.5)

                if effective_score > 0.7:
                    profile["weight"] = round(min(1.2, old_weight + 0.05), 3)
                elif effective_score < 0.3:
                    profile["weight"] = round(max(0.1, old_weight - 0.05), 3)

                adjustments[branch] = {
                    "old_weight": old_weight,
                    "new_weight": profile["weight"],
                    "effective_score": round(effective_score, 3),
                    "failure_count": failure_count,
                }

        self.adn["last_evolve"] = datetime.now().isoformat()
        self._save()

        return {
            "status": "evolved",
            "timestamp": self.adn["last_evolve"],
            "adjustments": adjustments,
        }

    # ──── Consultation ────

    def check_avoidance(self, proposed_context: str) -> list:
        """
        Vérifie si un contexte proposé déclenche des patterns d'évitement.
        Retourne liste des alertes avant d'agir.
        """
        alerts = []
        ctx_lower = proposed_context.lower()

        for branch in BRANCHES:
            ge = self.adn["genome_echecs"].get(branch, {})
            for avoidance in ge.get("learned_avoidance", []):
                trigger = avoidance.get("trigger", "").lower()
                if trigger and trigger in ctx_lower:
                    alerts.append({
                        "branch": branch,
                        "pattern": avoidance["pattern"],
                        "severity_threshold": avoidance.get("severity_threshold", 0.5),
                        "warning": f"Contexte similaire à échec précédent ({branch})",
                    })

        return alerts

    def get_summary(self) -> dict:
        """Résumé complet des deux mémoires."""
        summary = {}
        for branch in BRANCHES:
            g = self.adn["genome"].get(branch, {})
            ge = self.adn["genome_echecs"].get(branch, {})
            summary[branch] = {
                "success": {
                    "avg_score": g.get("avg_score", 0),
                    "samples": g.get("sample_count", 0),
                    "patterns": len(g.get("success_patterns", [])),
                },
                "failures": {
                    "avg_severity": ge.get("avg_severity", 0),
                    "samples": ge.get("sample_count", 0),
                    "avoidance_patterns": len(ge.get("learned_avoidance", [])),
                },
            }
        return summary


if __name__ == "__main__":
    d = DigestionADN()

    # Test : simuler des échecs
    print("=== Digestion échecs ===")
    r = d.digest_failure(
        atom_id="test-uuid-001",
        context="Tentative compression ratio 30x sur données massives",
        error="Perte d'information structurelle détectée",
        severity=0.7,
    )
    print(f"  → {r}")

    r2 = d.digest_failure(
        atom_id="test-uuid-002",
        context="Routage vers modèle lourd pour tâche simple",
        error="Latence inacceptable, VRAM dépassée",
        severity=0.4,
    )
    print(f"  → {r2}")

    # Test : vérifier les alertes d'évitement
    print("\n=== Vérification évitement ===")
    alerts = d.check_avoidance("Tentative compression ratio 30x")
    for a in alerts:
        print(f"  ⚠️ {a['warning']} (threshold: {a['severity_threshold']})")

    # Test : évolution
    print("\n=== Évolution ===")
    evo = d.evolve()
    print(f"  Status: {evo['status']}")
    for branch, adj in evo["adjustments"].items():
        print(f"  {branch}: {adj['old_weight']}→{adj['new_weight']} (eff: {adj['effective_score']})")

    # Résumé
    print("\n=== Résumé double mémoire ===")
    import json
    print(json.dumps(d.get_summary(), indent=2, ensure_ascii=False))