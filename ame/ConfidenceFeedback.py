#!/usr/bin/env python3
"""
ConfidenceFeedback.py — Boucle d'apprentissage par feedback.

Les atomes qui prédisent bien gagnent en confiance.
Ceux qui induisent en erreur perdent en confiance.

Mécanisme :
  1. MentalSandbox.simulate() → enregistre les atomes consultés + décision
  2. Quand le résultat réel est connu → feedback(atome_ids, outcome)
  3. confidence *= 1.1 (succès) ou confidence *= 0.9 (échec)
  4. Cap à 0.05 min / 1.0 max

Intégré dans CycleOrchestrator et MentalSandbox.
Zéro régression — try/except partout.
"""
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List

CONFIDENCE_LOG = Path("/home/horta/AME_Project/session_states/confidence_feedback.jsonl")
CONFIDENCE_GAIN = 1.1     # multiplier en cas de succès
CONFIDENCE_LOSS = 0.9     # multiplier en cas d'échec
CONFIDENCE_MIN = 0.05     # plancher
CONFIDENCE_MAX = 1.0      # plafond


class ConfidenceFeedback:
    """Boucle d'apprentissage — ajuste la confiance des atomes selon les résultats."""

    @staticmethod
    def record_consultation(simulation_ref: str, atom_ids: list,
                            action_name: str, decision: str = None):
        """
        Enregistre quels atomes ont été consultés pour une simulation.
        Appelé par MentalSandbox après simulate().
        """
        CONFIDENCE_LOG.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "type": "consultation",
            "simulation_ref": simulation_ref,
            "timestamp": datetime.now().isoformat(),
            "action": action_name,
            "atom_ids": atom_ids,
            "decision": decision,
        }
        with open(CONFIDENCE_LOG, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    @staticmethod
    def feedback(action_name: str, outcome: str,
                 simulation_ref: str = None) -> dict:
        """
        Reçoit le résultat d'une action et ajuste les atomes consultés.

        Args:
            action_name: nom de l'action (pour retrouver la consultation)
            outcome: "success" | "failure" | "partial"
            simulation_ref: optionnel, si None → cherche par action_name

        Returns:
            dict avec les ajustements effectués
        """
        if not CONFIDENCE_LOG.exists():
            return {"error": "pas d'historique de consultation"}

        # Retrouver les atomes consultés pour cette action
        matched_atoms = set()
        with open(CONFIDENCE_LOG) as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    if entry.get("type") != "consultation":
                        continue
                    if simulation_ref and entry.get("simulation_ref") == simulation_ref:
                        matched_atoms.update(entry.get("atom_ids", []))
                    elif not simulation_ref and entry.get("action") == action_name:
                        matched_atoms.update(entry.get("atom_ids", []))
                except:
                    continue

        if not matched_atoms:
            return {"error": "aucune consultation trouvée pour cette action",
                    "action": action_name}

        # Appliquer l'ajustement
        multiplier = CONFIDENCE_GAIN if outcome == "success" else CONFIDENCE_LOSS
        if outcome == "partial":
            multiplier = 1.0  # neutre

        adjusted = []
        for atom_id in matched_atoms:
            result = ConfidenceFeedback._adjust_atom(atom_id, multiplier)
            adjusted.append(result)

        return {
            "action": action_name,
            "outcome": outcome,
            "multiplier": multiplier,
            "atomes_consultés": len(matched_atoms),
            "ajustés": adjusted,
        }

    @staticmethod
    def _adjust_atom(atom_id: str, multiplier: float) -> dict:
        """Ajuste la confiance d'un atome dans le vault."""
        from VaultArborescent import VaultArborescent

        vault = VaultArborescent()
        if atom_id not in vault.vault:
            return {"atom_id": atom_id, "error": "introuvable"}

        atom = vault.vault[atom_id]
        old_conf = atom.get("confidence", 0.5)

        # Appliquer le multiplicateur avec cap
        new_conf = old_conf * multiplier
        new_conf = max(CONFIDENCE_MIN, min(CONFIDENCE_MAX, new_conf))

        atom["confidence"] = round(new_conf, 4)
        atom["last_feedback"] = datetime.now().isoformat()
        atom["feedback_count"] = atom.get("feedback_count", 0) + 1
        vault.save()

        return {
            "atom_id": atom_id[:12],
            "old_confidence": round(old_conf, 3),
            "new_confidence": round(new_conf, 3),
            "delta": round(new_conf - old_conf, 3),
        }

    @staticmethod
    def get_stats() -> dict:
        """Statistiques du système de feedback."""
        total = 0
        by_outcome = {}
        if CONFIDENCE_LOG.exists():
            with open(CONFIDENCE_LOG) as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        if entry.get("type") == "consultation":
                            total += 1
                    except:
                        pass

        return {
            "consultations_enregistrées": total,
            "confidence_gain": CONFIDENCE_GAIN,
            "confidence_loss": CONFIDENCE_LOSS,
            "min": CONFIDENCE_MIN,
            "max": CONFIDENCE_MAX,
        }


if __name__ == "__main__":
    import sys
    print("=== ConfidenceFeedback v1 ===")
    print(json.dumps(ConfidenceFeedback.get_stats(), indent=2, ensure_ascii=False))

    # Test
    if "--test" in sys.argv:
        print("\n--- TEST ---")
        # Simuler une consultation
        ConfidenceFeedback.record_consultation(
            "sim_S1e1s1",
            ["atom_uuid_1", "atom_uuid_2"],
            "DEBUG_TIMEOUT_API"
        )
        print("  Consultation enregistrée")

        # Simuler un feedback (peu importe si les atomes existent)
        r = ConfidenceFeedback.feedback(
            "DEBUG_TIMEOUT_API",
            outcome="success"
        )
        print(f"  Feedback: {json.dumps(r, indent=2, ensure_ascii=False)}")
