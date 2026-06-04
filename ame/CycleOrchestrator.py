#!/usr/bin/env python3
"""
CycleOrchestrator.py — Pont manquant entre Compres, Vault, VectorIndex.
Transforme le vault en cycle organique vivant.

Appelé depuis Compres._compress() après chaque sauvegarde.
Zéro régression — ne remplace rien, ne fait que connecter.

4 missions:
  1. Pré-insertion : check similarité sémantique avant add_atom()
  2. Post-compression : compact() automatique tous les N saves
  3. Atomes négatifs : détection corrections → score qui dégonfle avec les fixes
  4. Injection contexte : pomper les atomes pertinents + négatifs dans le flux
"""
import json, re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Tuple

VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")
NEGATIVE_PATH = Path("/home/horta/AME_Project/negatives_vault.json")  # cerveau dédié

# Seuils de similarité
SIMILAR_HIGH = 0.65   # trop similaire → rejet
SIMILAR_LINK = 0.40   # similaire mais distinct → link comme enfant
SIMILAR_LOW = 0.20    # un peu similaire → tag de parenté

# Décroissance du score négatif (constants déplacées dans NegativeVault)
# Compact automatique tous les N saves
COMPACT_INTERVAL = 10

MOTS_CORRECTION = [
    "corrigé","corrige","correction","fix","bug","erreur","error",
    "réparé","reparé","résolu","resolu","solution","patch",
    "problème","probleme","fail","echoué","echec","échec",
]


class CycleOrchestrator:
    """Pont central — connecte les modules existants sans les casser."""

    def __init__(self):
        self._save_count = 0  # compteur interne pour compact timing
        self._vault = None    # lazy load
        self._vi = None       # lazy load

    # ─────────────────────────────────────────────────────────
    # 1. PRÉ-INSERTION — appelé AVANT validate_proposal
    # ─────────────────────────────────────────────────────────

    def check_similarity(self, proposal_content: str,
                         keywords: list = None) -> dict:
        """
        Vérifie si une proposition est trop similaire à un atome existant.
        Retourne un dictionnaire d'instruction :
          {"action": "reject" | "link_child" | "suggest_parent" | "pass",
           "reason": "...", "target_atom_id": "..."}
        """
        vi = self._get_vector_index()
        if not vi:
            return {"action": "pass", "reason": "vector index indisponible"}

        similaires = vi.find_similar(proposal_content, n=3)
        if not similaires:
            return {"action": "pass", "reason": "aucun similaire"}

        top = similaires[0]
        sim = top["similarity"]
        atom = top["atom"]
        aid = atom.get("id")

        # ← Trop similaire → rejeter
        if sim >= SIMILAR_HIGH:
            return {
                "action": "reject",
                "reason": f"trop similaire à {aid} (cos={sim:.3f})",
                "similarity": sim,
                "target_atom_id": aid,
                "target_preview": atom.get("content", "")[:100],
            }

        # → Modérément similaire → link comme enfant
        if sim >= SIMILAR_LINK:
            return {
                "action": "link_child",
                "reason": f"similaire → enfant de {aid} (cos={sim:.3f})",
                "similarity": sim,
                "target_atom_id": aid,
                "target_preview": atom.get("content", "")[:100],
            }

        # → Faiblement similaire → suggérer parent sans forcer
        if sim >= SIMILAR_LOW:
            return {
                "action": "suggest_parent",
                "reason": f"faible similarité → parent candidate {aid}",
                "similarity": sim,
                "target_atom_id": aid,
                "target_preview": atom.get("content", "")[:100],
            }

        return {"action": "pass", "reason": f"similarité trop faible ({sim:.3f})"}

    # ─────────────────────────────────────────────────────────
    # 2. POST-COMPRESSION — compact automatique
    # ─────────────────────────────────────────────────────────

    def on_save(self, ref: str = None, summary: str = None,
                keywords: list = None) -> dict:
        """
        Appelé après chaque Compres._compress().
        Incrémente le compteur et déclenche compact() tous les N saves.
        """
        self._save_count += 1
        result = {"save_count": self._save_count}

        # Live decay adaptatif (à chaque save, pas seulement au rêve)
        try:
            ld = self._live_decay()
            if ld.get("accelerated", 0) or ld.get("protected", 0):
                result["live_decay"] = ld
        except Exception as e:
            pass

        # Compact périodique
        if self._save_count % COMPACT_INTERVAL == 0:
            vault = self._get_vault()
            if vault:
                try:
                    c = vault.compact(merge_threshold=0.65)
                    result["compact"] = c
                except Exception as e:
                    result["compact"] = {"error": str(e)}

        # Traitement des atomes négatifs
        if summary and keywords:
            neg = self._process_negative_atoms(ref, summary, keywords)
            if neg:
                result["negative"] = neg

        return result

    # ─────────────────────────────────────────────────────────
    # LIVE DECAY ADAPTATIF
    # ─────────────────────────────────────────────────────────

    def _live_decay(self) -> dict:
        """
        Déclin adaptatif des atomes — à chaque save.

        Règles :
          - Standard : vault.auto_decay() check timestamp (14j→stale, 60j→eclipsed)
          - Accéléré : confiance < 0.3 + accès < 3 → stale après 7j
          - Protégé  : confiance > 0.8 → prolongé (reset horloge)
          - Enfants actifs → parent protégé
        """
        vault = self._get_vault()
        if not vault:
            return {}

        now = datetime.now()
        result = {"accelerated": 0, "protected": 0, "children_protected": 0}

        # 1. Standard timer
        vault.auto_decay()

        # 2. Analyse chaque atome actif
        for aid, atom in list(vault.vault.items()):
            if not isinstance(atom, dict) or "content" not in atom:
                continue

            status = atom.get("status", "active")
            if status in ("eclipsed",):
                continue

            conf = atom.get("confidence", 0.5)
            access = atom.get("access_count", 0)
            children = atom.get("children", [])
            last_access = atom.get("last_accessed", atom.get("timestamp", ""))

            try:
                last_dt = datetime.fromisoformat(last_access) if last_access else now
            except:
                last_dt = now
            days = (now - last_dt).days

            # Accéléré : confiance basse + jamais utilisé
            if status == "active" and days >= 7 and conf < 0.3 and access < 3:
                vault.set_status(aid, "stale")
                result["accelerated"] += 1

            # Protégé : confiance haute → reset horloge
            elif status == "active" and days >= 20 and conf > 0.8:
                atom["last_accessed"] = now.isoformat()
                result["protected"] += 1

            # Protégé par enfants : si des enfants sont encore actifs
            if status == "stale" and children:
                active_children = sum(
                    1 for cid in children
                    if cid in vault.vault
                    and vault.vault[cid].get("status") == "active"
                )
                if active_children > 0:
                    vault.set_status(aid, "active")  # réactiver le parent
                    result["children_protected"] += 1

        return result

    # ─────────────────────────────────────────────────────────
    # PONT NÉGATIF → POSITIF

    def _bridge_negative_to_positive(self, neg_result: dict,
                                     contexte: str, domaine: str) -> Optional[dict]:
        """
        Crée un atome LESSON dans le vault positif quand l'attention ≤ 0.
        Le contenu est fixe (SANS nombre de corrections) pour éviter les doublons.
        Si la leçon existe déjà, la force en "active" au lieu de laisser en "draft".
        """
        improvement = neg_result.get("improvement_score", 0)
        action = neg_result.get("action", "")
        fix_count = neg_result.get("fix_count", 0)

        vault = self._get_vault()
        if not vault:
            return None

        atom_id = neg_result.get("atom_id", "")
        # Contenu FIXE — sans fix_count/improvement → SHA256 stable
        lesson_content = f"[LEÇON] {contexte}"

        # 1. Chercher si une leçon avec ce contenu existe déjà dans le vault
        existing = None
        for aid, atom in list(vault.vault.items()):
            if not isinstance(atom, dict):
                continue
            if atom.get("content") == lesson_content:
                existing = aid
                break

        if existing:
            # Leçon existe → forcer en actif et augmenter la confiance
            old_conf = vault.vault[existing].get("confidence", 0.5)
            new_conf = min(1.0, old_conf + 0.05 * fix_count)
            vault.vault[existing]["confidence"] = new_conf
            vault.vault[existing]["status"] = "active"
            vault.vault[existing]["status_changed"] = datetime.now().isoformat()
            vault.vault[existing]["metadata"]["fix_count"] = fix_count
            vault.vault[existing]["metadata"]["improvement_score"] = improvement
            vault.vault[existing]["metadata"]["bridged_at"] = datetime.now().isoformat()
            vault.save()
            return {
                "lesson_id": existing[:12],
                "fix_count": fix_count,
                "improvement": improvement,
                "updated": True,
            }

        # 2. Nouvelle leçon — créer via add_atom (gatekeeper check)
        vresult = vault.add_atom(
            content=lesson_content,
            source=f"negative_bridge_{atom_id[:8] if atom_id else '?'}",
            tags=["lesson", "auto", domaine, "bridge"],
            confidence=0.85,
            metadata={
                "type": "lesson",
                "source_negative_id": atom_id,
                "fix_count": fix_count,
                "improvement_score": improvement,
                "bridged_at": datetime.now().isoformat(),
            },
        )

        if vresult.get("accepted"):
            vault.set_status(vresult["atom_id"], "active")
            vault.save()
            return {
                "lesson_id": vresult["atom_id"][:12],
                "fix_count": fix_count,
                "improvement": improvement,
            }

        # Gatekeeper a bloqué (SHA256 doublon) → c'est un doublon inattendu
        # (le scan ligne 1 aurait dû le trouver, mais sécurité)
        return None

    def _process_negative_atoms(self, ref: str, summary: str,
                                keywords: list) -> Optional[dict]:
        """Détecte corrections/erreurs → NegativeVault + pont si leçon.
        Le pont vers positif ne se déclenche QUE quand l'attention ≤ 0
        (l'erreur est apprise). Les leçons sont alors forcées en actif."""
        summary_lower = summary.lower()

        mots_trouves = [m for m in MOTS_CORRECTION if m in summary_lower]
        if not mots_trouves:
            return None

        contexte = self._extraire_contexte_erreur(summary, mots_trouves)
        domaine = self._detecter_domaine(keywords)

        nv = self._get_negative_vault()
        if not nv:
            return None

        # Appel NegativeVault
        result = nv.detect_or_update(
            content=contexte,
            domaine=domaine,
            session_ref=ref,
            keywords=keywords,
        )

        # Pont négatif→positif — UNIQUEMENT si attention ≤ 0 (leçon apprise)
        if result:
            attention = result.get("attention_priority", 1.0)
            if attention <= 0:
                lesson = self._bridge_negative_to_positive(result, contexte, domaine)
                if lesson:
                    result["lesson_created"] = lesson
                    # Leçon mature → on éclipse le négatif
                    # Si l'erreur revient, _find_similar le retrouve et le ressuscite
                    atom_id = result.get("atom_id")
                    if atom_id and atom_id in nv.atoms:
                        nv.atoms[atom_id].status = "eclipsed"
                        nv.atoms[atom_id].status_changed = datetime.now().isoformat()
                        nv.save()

        return result

    @staticmethod
    def _extraire_contexte_erreur(summary: str, mots: list) -> str:
        """Extrait la phrase contenant un mot de correction."""
        phrases = re.split(r'[.!?\n]', summary)
        for p in phrases:
            p = p.strip()
            if any(m in p.lower() for m in mots):
                return p[:300]
        return summary[:200]

    @staticmethod
    def _detecter_domaine(keywords: list) -> str:
        """Détecte le domaine à partir des keywords."""
        domain_map = {
            "vault": ["vault", "memoir", "atome", "stockage", "aegis"],
            "pipeline": ["pipeline", "flux", "compres", "smartfilter"],
            "routing": ["routeur", "dual_brain", "llm", "modele", "api", "ollama"],
            "memory": ["session", "compression", "save", "contexte"],
            "selection": ["critique", "selection", "filtre", "priorité"],
        }
        kw_set = set(k.lower() for k in (keywords or []))
        best_domain = "general"
        best_score = 0
        for domain, mots_d in domain_map.items():
            score = sum(1 for m in mots_d if m in kw_set)
            if score > best_score:
                best_score = score
                best_domain = domain
        return best_domain

    # ─────────────────────────────────────────────────────────
    # 4. INJECTION CONTEXTE — pomper atomes pertinents + négatifs
    # ─────────────────────────────────────────────────────────

    def get_injection_context(self, query: str, max_atoms: int = 5) -> str:
        """
        Retourne un texte formaté avec les atomes des DEUX cerveaux.
        Requête le vault principal (VectorIndex) + le cerveau négatif.
        """
        vi = self._get_vector_index()
        nv = self._get_negative_vault()

        lines = ["\n≡ CERVEAU POSITIF (Vault Arborescent) =="]

        # Cerveau positif via VectorIndex
        if vi:
            similaires = vi.find_similar(query, n=max_atoms)
            for s in similaires:
                atom = s["atom"]
                if atom.get("type") == "negative":
                    continue
                lines.append(
                    f"  [{atom.get('id','?')[:8]}] "
                    f"sim={s['similarity']:.2f} | "
                    f"{atom.get('content','')[:120]}"
                )
        else:
            lines.append("  (vector index indisponible)")

        # Cerveau négatif via NegativeVault
        if nv:
            neg_str = nv.get_injection_string(query, max_atoms=3)
            if neg_str:
                lines.append(neg_str)

        if len(lines) <= 2:
            return ""

        return "\n".join(lines)

    def get_injection_context_with_ids(self, query: str,
                                       max_atoms: int = 5) -> Tuple[str, list]:
        """
        Comme get_injection_context mais retourne aussi la liste des IDs
        des atomes consultés (pour ConfidenceFeedback).
        """
        vi = self._get_vector_index()
        nv = self._get_negative_vault()
        atom_ids = []

        lines = ["\n≡ CERVEAU POSITIF (Vault Arborescent) =="]

        if vi:
            similaires = vi.find_similar(query, n=max_atoms)
            for s in similaires:
                atom = s["atom"]
                if atom.get("type") == "negative":
                    continue
                aid = atom.get("id")
                if aid:
                    atom_ids.append(aid)
                lines.append(
                    f"  [{aid[:8] if aid else '?'}] "
                    f"sim={s['similarity']:.2f} | "
                    f"{atom.get('content','')[:120]}"
                )
        else:
            lines.append("  (vector index indisponible)")

        if nv:
            neg_str = nv.get_injection_string(query, max_atoms=3)
            if neg_str:
                lines.append(neg_str)
                # Extraire les IDs du cerveau négatif
                for line in neg_str.split("\n"):
                    m = re.search(r'\[([a-f0-9\-]{36}|[a-f0-9]{8})\]', line)
                    if m:
                        atom_ids.append(m.group(1))

        if len(lines) <= 2:
            return "", []

        return "\n".join(lines), atom_ids

    # ─────────────────────────────────────────────────────────
    # 5. RÊVE NOCTURNE — consolidation automatique
    # ─────────────────────────────────────────────────────────

    def dream(self, **kwargs) -> dict:
        """Lance le rêve nocturne complet."""
        try:
            from DreamConsolidator import DreamConsolidator
            d = DreamConsolidator(verbose=self.verbose if hasattr(self, 'verbose') else False)
            return d.dream(**kwargs)
        except Exception as e:
            return {"error": str(e)}

    # ─────────────────────────────────────────────────────────
    # 6. FEEDBACK DE CONFIANCE
    # ─────────────────────────────────────────────────────────

    def feedback(self, action_name: str, outcome: str,
                 simulation_ref: str = None) -> dict:
        """Envoie un feedback sur une action → ajuste la confiance des atomes."""
        try:
            from ConfidenceFeedback import ConfidenceFeedback
            return ConfidenceFeedback.feedback(action_name, outcome, simulation_ref)
        except Exception as e:
            return {"error": str(e)}

    def record_consultation(self, simulation_ref: str, atom_ids: list,
                            action_name: str):
        """Enregistre quels atomes ont été consultés."""
        try:
            from ConfidenceFeedback import ConfidenceFeedback
            ConfidenceFeedback.record_consultation(
                simulation_ref, atom_ids, action_name
            )
        except Exception:
            pass

    # ─────────────────────────────────────────────────────────
    # 7. INTÉGRATION VAULT — propose un parent intelligent
    # ─────────────────────────────────────────────────────────

    def suggest_parent(self, vault, content: str,
                       keywords: list) -> Optional[str]:
        """Trouve le meilleur parent pour un nouvel atome."""
        vi = self._get_vector_index()
        if not vi:
            return None

        similaires = vi.find_similar(content, n=5)
        if not similaires:
            return None

        # Prendre le plus similaire qui n'est pas un négatif
        for s in similaires:
            atom = s["atom"]
            if atom.get("type") == "negative":
                continue
            if s["similarity"] >= 0.30:
                return atom.get("id")
        return None

    # ─────────────────────────────────────────────────────────
    # 8. UTILITAIRES
    # ─────────────────────────────────────────────────────────

    def _get_vault(self):
        if self._vault is None:
            try:
                from VaultArborescent import VaultArborescent
                self._vault = VaultArborescent(str(VAULT_PATH))
            except Exception:
                return None
        return self._vault

    def _get_vector_index(self):
        if self._vi is None:
            try:
                from VectorIndex import VectorIndex
                self._vi = VectorIndex()
                self._vi.load_from_vault()
            except Exception:
                return None
        return self._vi

    def _get_negative_vault(self):
        try:
            from NegativeVault import NegativeVault
            return NegativeVault(str(NEGATIVE_PATH))
        except Exception:
            return None

    def reset_vault(self):
        """Force le rechargement du vault (après modification externe)."""
        self._vault = None
        self._vi = None

    def get_status(self) -> dict:
        vault = self._get_vault()
        nv = self._get_negative_vault()

        # VectorIndex: lazy, ne PAS builder ici (coût O(V×N×L))
        vi = getattr(self, '_vi', None)
        vi_status = {"built": False, "vocab_size": 0}
        if vi and vi._built:
            vi_status = {"built": True, "vocab_size": len(vi.tfidf._vocab)}

        neg_stats = {"total": 0, "active": 0, "avg_attention": 0}
        if nv:
            neg_stats = nv.get_stats()

        # DreamConsolidator status
        dream_available = False
        try:
            from DreamConsolidator import DreamConsolidator
            dream_available = True
        except:
            pass

        # ConfidenceFeedback stats
        fb_stats = {"consultations": 0}
        try:
            from ConfidenceFeedback import ConfidenceFeedback
            fb_stats = ConfidenceFeedback.get_stats()
        except:
            pass

        return {
            "save_count": self._save_count,
            "vault_positif": {
                "atomes": len(vault.vault) if vault else 0,
                "loaded": vault is not None,
            },
            "vector_index": vi_status,
            "vault_negatif": neg_stats,
            "dream_consolidator": {"available": dream_available},
            "confidence_feedback": fb_stats,
            "similar_high": SIMILAR_HIGH,
            "similar_link": SIMILAR_LINK,
            "compact_interval": COMPACT_INTERVAL,
        }


# Singleton
cycle = CycleOrchestrator()


# ─────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    print("=== CycleOrchestrator v1.0 ===")
    print(json.dumps(cycle.get_status(), indent=2, ensure_ascii=False))

    if "--test" in sys.argv:
        # Test pré-insertion
        print("\n--- TEST: check_similarity ---")
        test_content = "le gatekeeper valide les atomes avant insertion"
        sim = cycle.check_similarity(test_content)
        print(f"  '{test_content[:60]}...'")
        print(f"  → {json.dumps(sim, indent=2, ensure_ascii=False)}")

        # Test injection contexte
        print("\n--- TEST: get_injection_context ---")
        ctx = cycle.get_injection_context("compression vault mémoire")
        print(ctx[:500] if ctx else "  (rien)")

        # Test stats
        print(f"\n--- STATS ---")
        print(json.dumps(cycle.get_status(), indent=2, ensure_ascii=False))
