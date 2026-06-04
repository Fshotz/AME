#!/usr/bin/env python3
"""
N_CritiqueInterne — Validation qualité avant persistance en atome AEGIS.

Rôle : filtres les informations candidates pour devenir des atomes persistants.
Seules les informations qui passent la critique arrivent au Vault.

Critères d'acceptation :
  1. Valeur ajoutée (pas de bruit, pas de redondance)
  2. Originalité (pas déjà dans le vault ?)
  3. Pertinence (utile pour AME/long terme)
  4. Clarté (bien formulé, pas ambigu)

USAGE:
  from N_CritiqueInterne import CritiqueInterne
  critique = CritiqueInterne()
  result = critique.evaluate("texte candidat pour atome")
  if result["accepted"]:
      # créer l'atome
  else:
      # garder dans buffer transitoire uniquement
"""

import re
from typing import Dict, Any

class CritiqueInterne:
    """
    Système de validation interne des informations candidates.
    
    Score minimum : 0.60 (filtre >80% du bruit)
    4 axes évalués :
      - valeur_ajoutée : contient-il un insight réel ?
      - originalité : pas déjà connu / pas redondant ?
      - pertinence : utile pour l'évolution d'AME ?
      - clarte : bien formulé, compréhensible ?
    """

    # Mots qui indiquent du bruit / à rejeter rapidement
    REJECT_KEYWORDS = [
        "rien de nouveau", "pas de changement", "identique", "idem",
        "same", "no change", "no result", "error: ok", "heartbeat",
        "pong", "ping", "test test", "blabla", "blablah",
    ]

    # Mots qui indiquent de la valeur / à accepter rapidement
    ACCEPT_KEYWORDS = [
        "décision", "choix", "correction", "leçon", "important",
        "critique", "essentiel", "architecture", "API", "bug", "fix",
        "nouveauté", "ajouté", "modifié", "supprimé", "créé", "insight",
        "trend", "priorité", "plan", "objectif",
    ]

    MIN_SCORE = 0.60  # Score minimum pour accepter un atome

    def __init__(self):
        pass

    def evaluate(self, content: str, existing_atoms: list = None) -> Dict[str, Any]:
        """
        Évalue si le contenu mérite de devenir un atome persistant.
        
        Args:
            content: le texte candidat
            existing_atoms: liste des atomes existants (pour check originalité)
            
        Returns:
            {
                "accepted": bool,
                "score": float,
                "reasons": {axes détaillés},
                "message": str,
            }
        """
        if not content or len(content.strip()) < 20:
            return {
                "accepted": False,
                "score": 0.0,
                "reasons": {"too_short": True},
                "message": "Contenu trop court pour être persisté",
            }

        axes = {}

        # Axe 1 : Valeur ajoutée
        valor = self._eval_valeur_ajoutee(content)
        axes["valeur_ajoutee"] = {"score": valor, "weight": 0.35}

        # Axe 2 : Originalité (simple check redondance lexicale)
        orig = self._eval_originalite(content, existing_atoms)
        axes["originalite"] = {"score": orig, "weight": 0.25}

        # Axe 3 : Pertinence
        pert = self._eval_pertinence(content)
        axes["pertinence"] = {"score": pert, "weight": 0.25}

        # Axe 4 : Clarté
        clar = self._eval_clarte(content)
        axes["clarte"] = {"score": clar, "weight": 0.15}

        # Score pondéré
        total = sum(
            v["score"] * v["weight"] for v in axes.values()
        )

        accepted = total >= self.MIN_SCORE

        reasons = self._build_reasons(axes, total, accepted)

        return {
            "accepted": accepted,
            "score": round(total, 3),
            "reasons": reasons,
            "message": reasons["summary"],
        }

    def _eval_valeur_ajoutee(self, content: str) -> float:
        """Évalue la valeur intrinsèque du contenu."""
        score = 0.5  # Base
        lower = content.lower()

        # Bonus mots-value
        for kw in self.ACCEPT_KEYWORDS:
            if kw in lower:
                score += 0.15
                break

        # Penalty mots-bruit
        for kw in self.REJECT_KEYWORDS:
            if kw in lower:
                score -= 0.3
                break

        # Bonus longueur raisonnable (pas trop court, pas trop long)
        if 30 < len(content) < 2000:
            score += 0.15
        elif len(content) < 15:
            score -= 0.2

        # Bonus structure (liste, phrase complète, code)
        if any(c in content for c in ["\n", "\n-", "\n1.", "\n•", ": "]):
            score += 0.1

        return max(0.0, min(1.0, score))

    def _eval_originalite(self, content: str, existing_atoms: list = None) -> float:
        """Check basique de redondance."""
        score = 0.9  # Presume neuf

        if not existing_atoms:
            return score

        # Check overlap lexical (simple n-gram check)
        content_words = set(re.findall(r'\b[a-z]{4,}\b', content.lower()))
        if not content_words:
            return 0.5

        max_overlap = 0
        for atom in existing_atoms:
            atom_text = atom.get("content", "")
            atom_words = set(re.findall(r'\b[a-z]{4,}\b', atom_text.lower()))
            if not atom_words:
                continue
            overlap = len(content_words & atom_words) / max(len(content_words), 1)
            max_overlap = max(max_overlap, overlap)

        # Si >70% overlap, probablement redondant
        if max_overlap > 0.7:
            score = 0.1
        elif max_overlap > 0.4:
            score = 0.5

        return score

    def _eval_pertinence(self, content: str) -> float:
        """Estime l'utilité long terme."""
        score = 0.5
        lower = content.lower()

        # Mots pertinents pour AME
        relevant = [
            "ame", "aegis", "vault", "atome", "architecture", "session",
            "reset", "compress", "memory", "personnalité", "dna",
            "workflow", "pipeline", "tendance", "benchmark", "plan",
            "v5", "roadmap", "objectif", "priorit",
        ]
        for kw in relevant:
            if kw in lower:
                score += 0.15
                break

        # Structure technique → pertinent
        if re.search(r'[{}]\[|\w+[=<>]|def |class |\.\w+\(', content):
            score += 0.2

        return max(0.0, min(1.0, score))

    def _eval_clarte(self, content: str) -> float:
        """Check basique de qualité rédactionnelle."""
        score = 0.7

        # Penalty trop court
        if len(content) < 20:
            score -= 0.3

        # Penalty pas de ponctuation
        if not any(c in content for c in [".", ":", "-", "\n", "!" , "?"]):
            score -= 0.15

        # Bonus phrases complètes
        sentences = re.split(r'[.!?]', content)
        if max(len(s.strip()) for s in sentences if s.strip()) > 10:
            score += 0.15

        return max(0.0, min(1.0, score))

    def _build_reasons(self, axes, total, accepted):
        """Construct le résumé des raisons."""
        reasons = {"axes": {}, "summary": ""}

        for name, data in axes.items():
            reasons["axes"][name] = round(data["score"], 3)

        if accepted:
            reasons["summary"] = (
                f"✅ Accepté — score {total:.3f} ≥ {self.MIN_SCORE}. "
                f"Axes: valeur={axes['valeur_ajoutee']['score']:.2f}, "
                f"originalité={axes['originalite']['score']:.2f}, "
                f"pertinence={axes['pertinence']['score']:.2f}, "
                f"clarté={axes['clarte']['score']:.2f}"
            )
        else:
            weak = ""
            for name, data in axes.items():
                if data["score"] < 0.5:
                    weak += f" {name}={data['score']:.2f};"
            reasons["summary"] = (
                f"❌ Rejeté — score {total:.3f} < {self.MIN_SCORE}."
                f"Faiblesse:{weak}"
            )

        return reasons
