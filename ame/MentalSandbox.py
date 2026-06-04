#!/usr/bin/env python3
"""
MentalSandbox.py — Simulation prédictive avant action.

AVANT de lancer une action, simule 3 scénarios possibles,
analyse les risques, compare avec l'Histoire du Système,
et recommande le meilleur chemin.

CONSULTE les deux cerveaux à chaque réflexion :
  - Vault Arborescent (positif) → atomes passés similaires
  - NegativeVault → problèmes persistant + leçons apprises

USAGE:
    from MentalSandbox import MentalSandbox
    ms = MentalSandbox()
    result = ms.simulate(action_name, context, options=["opt1","opt2","opt3"])
    # Retourne le meilleur scénario + analyse de risque
"""
import json
import uuid
import random
import math
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

HIST_PATH = Path("/home/horta/AME_Project/session_states/simulation_history.json")
VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")
NEG_PATH = Path("/home/horta/AME_Project/negatives_vault.json")

# Profils ADN
STRATEGIST_WEIGHTS = {"accuracy": 0.9, "risk_tolerance": 0.3, "creativity": 0.5}
PIONEER_WEIGHTS = {"accuracy": 0.6, "risk_tolerance": 0.9, "creativity": 0.9}

# CycleOrchestrator (try/except — 0 régression)
ORCHESTRATOR_AVAILABLE = False
try:
    from CycleOrchestrator import CycleOrchestrator
    ORCHESTRATOR_AVAILABLE = True
except ImportError:
    pass


class Scenario:
    """Un scénario simulé."""
    def __init__(self, label, description, outcomes, risk_level, confidence):
        self.label = label
        self.description = description
        self.outcomes = outcomes  # dict {outcome_type: probability}
        self.risk_level = risk_level  # 0-1
        self.confidence = confidence  # 0-1
        self.timestamp = datetime.now().isoformat()
        self.score = self._calc_score()

    def _calc_score(self):
        succ = self.outcomes.get("success", 0)
        risk_penalty = self.risk_level * 0.3
        confidence_bonus = self.confidence * 0.2
        return round(succ * 0.6 + confidence_bonus - risk_penalty, 3)

class HistoryDB:
    """Base d'historique des simulations passées."""
    def __init__(self):
        if not HIST_PATH.exists():
            self._init()
        self._load()

    def _init(self):
        with open(HIST_PATH, 'w') as f:
            json.dump({"simulations": [], "stats": {"total": 0, "best_outcomes": []}}, f)

    def _load(self):
        with open(HIST_PATH, 'r') as f:
            self.data = json.load(f)

    def save_sim(self, action_name, scenarios, winner):
        self._load()
        entry = {
            "at": datetime.now().isoformat(),
            "action": action_name,
            "scenarios_count": len(scenarios),
            "winner": winner.label if winner else None,
            "winner_score": winner.score if winner else 0,
        }
        self.data["simulations"].append(entry)
        self.data["stats"]["total"] += 1
        with open(HIST_PATH, 'w') as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        return entry

    def get_similar(self, action_name, limit=5):
        """Retrouve des simulations similaires passées (fuzzy match)."""
        self._load()
        sims = self.data.get("simulations", [])
        scored = []
        for s in sims:
            score = 0
            if action_name.lower() in s.get("action", "").lower():
                score += 3
            for ch in action_name[:4]:
                if ch in s.get("action", "").lower():
                    score += 1
            scored.append((score, s))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [s[1] for s in scored[:limit] if s[0] > 0]

class RiskAnalyzer:
    """Analyse de risque basée sur l'Histoire du Système + cerveaux."""
    @staticmethod
    def assess(action_name, outcomes, history_results, vault_context=""):
        base = sum(outcomes.values()) / len(outcomes) if outcomes else 0.5
        # Ajustement selon l'histoire
        if history_results:
            past_success_rate = sum(1 for h in history_results if h.get("winner_score", 0) > 0.5)
            past_success_rate /= len(history_results)
            base = base * 0.6 + past_success_rate * 0.4
        # Ajustement selon le cerveau négatif (leçons apprises réduisent le risque)
        if "LEÇON" in vault_context:
            base = min(1.0, base + 0.1)  # les leçons apprises = plus de confiance
        if "ATTENTION" in vault_context:
            base = max(0.1, base - 0.15)  # problèmes persistants = plus risqué
        risk = 1.0 - base
        return round(max(0.0, min(1.0, risk)), 3)

class OutcomePredictor:
    """Prédit les résultats possibles en combinant plusieurs heuristiques."""
    @staticmethod
    def predict(action_name, option_desc, adn_profile="strategist", vault_context=""):
        W = STRATEGIST_WEIGHTS if adn_profile == "strategist" else PIONEER_WEIGHTS
        # Heuristique 1: Similarité contextuelle
        ctx_score = min(len(option_desc) / 50, 1.0) * W["accuracy"]
        # Heuristique 2: Complexité
        complexity = 1.0 / (1.0 + len(option_desc.split()) * 0.1)
        comp_score = complexity * (1.0 - W["risk_tolerance"])
        # Heuristique 3: Créativité
        creativity = W["creativity"] * (1.0 if "nouveau" in option_desc.lower() or "innovant" in option_desc.lower() else 0.5)

        # Bonus cerveau positif : si atomes pertinents dans le contexte
        if "sim=" in vault_context:
            ctx_score = min(1.0, ctx_score + 0.1)  # atomes passés = meilleure décision

        # Pénalité cerveau négatif : si attention sur ce domaine
        action_lower = action_name.lower()
        if vault_context and "ATTENTION" in vault_context:
            # Vérifier si l'action touche un domaine à problème
            if any(m in action_lower for m in ["api", "timeout", "bug", "fix", "erreur"]):
                ctx_score = max(0.1, ctx_score - 0.2)

        # Probabilités pondérées
        success = round(min(1.0, (ctx_score + comp_score + creativity) / 3.0), 3)
        partial = round(0.3 + (1.0 - W["risk_tolerance"]) * 0.3, 3)
        failure = round(max(0.05, 1.0 - success - partial), 3)
        return {"success": success, "partial_success": partial, "failure": failure}

class MentalSandbox:
    """
    Classe principale — simule, analyse, recommande.
    Consulte les deux cerveaux à chaque réflexion.
    """
    def __init__(self, adn_profile="strategist"):
        self.adn = adn_profile
        self.history = HistoryDB()
        self.predictor = OutcomePredictor()
        self.analyzer = RiskAnalyzer()
        self._orch = None  # lazy load

    def get_history_summary(self) -> dict:
        self.history._load()
        return {
            "total_simulations": self.history.data.get("stats", {}).get("total", 0),
            "recent": self.history.data.get("simulations", [])[-5:],
        }

    def simulate(self, action_name: str, context: str, options: List[str],
                 constraints: Optional[dict] = None) -> dict:
        """
        Simule 3 scénarios, analyse les risques, recommande.
        Consulte les deux cerveaux avant chaque prédiction.
        """
        # 0. Consultation des deux cerveaux (1 appel, pas 2)
        vault_context = ""
        atom_ids = []
        if ORCHESTRATOR_AVAILABLE:
            try:
                if self._orch is None:
                    self._orch = CycleOrchestrator()
                query = f"{action_name} {context[:200]}"
                vault_context, atom_ids = self._orch.get_injection_context_with_ids(
                    query, max_atoms=4
                )
            except Exception:
                pass

        # 1. Gérer options (max 3)
        if not options:
            options = [context[:200]]
        options = options[:3]

        # 2. Générer scenarii
        scenarios = []
        for i, opt in enumerate(options):
            outcomes = self.predictor.predict(action_name, opt, self.adn, vault_context)
            risk = self.analyzer.assess(action_name, outcomes, [], vault_context)
            descriptif = f"Scénario {i+1}: {opt[:150]}"
            scenarios.append(Scenario(
                label=f"SC-{i+1}-{action_name[:8].upper()}",
                description=descriptif,
                outcomes=outcomes,
                risk_level=risk,
                confidence=0.7 + random.random() * 0.2,
            ))

        # 3. Trier par score et choisir le gagnant
        scenarios.sort(key=lambda s: s.score, reverse=True)
        winner = scenarios[0] if scenarios else None

        # 4. Analyse complète de risque avec historique + cerveaux
        past_similar = self.history.get_similar(action_name)
        overall_risk = self.analyzer.assess(action_name,
            winner.outcomes if winner else {}, past_similar, vault_context)

        # 5. Sauvegarder
        self.history.save_sim(action_name, scenarios, winner)

        # 6. Enregistrer les atomes consultés pour ConfidenceFeedback
        if atom_ids:
            sim_ref = f"sim_S{datetime.now().strftime('%H%M%S')}"
            try:
                if self._orch:
                    self._orch.record_consultation(sim_ref, atom_ids, action_name)
            except Exception:
                pass

        # 6. Construire recommandation
        recommendation = self._build_recommendation(
            action_name, winner, scenarios, overall_risk, past_similar, constraints, vault_context)

        return {
            "winner_label": winner.label if winner else None,
            "winner_score": winner.score if winner else 0,
            "scenarios": [
                {"label": s.label, "score": s.score, "outcomes": s.outcomes,
                 "risk": s.risk_level, "desc": s.description}
                for s in scenarios
            ],
            "risk_assessment": overall_risk,
            "historical_matches": len(past_similar),
            "vault_consulted": bool(vault_context),
            "recommendation": recommendation,
        }

    def _build_recommendation(self, action, winner, scenarios, risk, history, constraints, vault_context):
        r = {
            "proceed": risk < 0.6,
            "confidence_winner": winner.score if winner else 0,
            "best_scenario": winner.label if winner else None,
            "warning": [] if risk < 0.4 else ["RISQUE ÉLEVÉ"],
            "suggested_adjustments": []
        }
        if risk > 0.6:
            r["proceed"] = False
            r["warning"].append("Risque trop élevé — recommande révision")
            r["suggested_adjustments"].append("Réduire l'étendue de l'action")
        if history:
            r["learning_from_past"] = f"{len(history)} cas similaires en historique"
        if vault_context:
            r["vault_insights"] = vault_context[:300]
            if "ATTENTION" in vault_context:
                r["suggested_adjustments"].append("Attention: problèmes persistants sur ce domaine")
            if "LEÇON" in vault_context:
                r["suggested_adjustments"].append("Leçons apprises disponibles sur ce sujet")
        if constraints:
            r["constraints_checked"] = True
        return r

    def get_history_summary(self) -> dict:
        self.history._load()
        return {
            "total_simulations": self.history.data.get("stats", {}).get("total", 0),
            "recent": self.history.data.get("simulations", [])[-5:],
        }


if __name__ == "__main__":
    print("MentalSandbox v2 — 2 cerveaux actifs")
    ms = MentalSandbox(adn_profile="strategist")
    r = ms.simulate("DEBUG TIMEOUT API", "Connexion API lente avec timeout",
        options=["Augmenter le timeout", "Ajouter retry pattern", "Changer de provider"])
    print(json.dumps(r, indent=2, ensure_ascii=False))
    print(f"\nCerveaux consultés: {r.get('vault_consulted', False)}")
