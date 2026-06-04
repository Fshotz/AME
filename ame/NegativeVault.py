#!/usr/bin/env python3
"""
NegativeVault.py — Cerveau dédié aux atomes négatifs.

Sépare complètement les négatifs du vault principal.
Scoring inverse : plus un problème est corrigé, plus il devient
une "leçon apprise" (improvement_score monte).

2 lectures :
  - attention_priority → ce qui nécessite encore de l'attention
  - lesson_value → ce qu'on a appris en corrigeant

Never purged — l'historique des erreurs est conservé.
"""
import json, uuid, math, re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List

NEGATIVE_PATH = Path("/home/horta/AME_Project/negatives_vault.json")

# Scoring
INITIAL_SEVERITY = 1.0
IMPROVEMENT_PER_FIX = 0.2          # chaque correction monte l'improvement
DECAY_SEVERITY_PER_FIX = 0.05      # chaque correction réduit un peu la sévérité
ATTENTION_WEIGHT = 1.0             # pondération attention
LESSON_WEIGHT = 0.15               # pondération leçon (l'improvement compte moins pour l'attention)

# Cycle de vie
STALE_AFTER_DAYS = 60              # pas de correction depuis 60j → stale
ECLIPSE_AFTER_DAYS = 180           # 6 mois sans correction → eclipsed (mais pas supprimé)
MAX_LESSON_ECLIPSE = 10            # si improvement_score > 10 → eclipsed (conquis)

# Domaines
DOMAIN_KEYWORDS = {
    "vault": ["vault", "memoir", "atome", "stockage"],
    "pipeline": ["pipeline", "flux", "compres", "smartfilter"],
    "routing": ["routeur", "llm", "modele", "api", "ollama", "deepseek"],
    "session": ["session", "compression", "save", "contexte"],
    "selection": ["critique", "filtre", "priorite", "evaluation"],
    "securite": ["token", "secret", "perm", "auth", "acces"],
    "reseau": ["webhook", "timeout", "dns", "connexion"],
    "code": ["bug", "erreur", "exception", "crash", "traceback"],
}


class NegativeAtom:
    """Un atome négatif avec scoring bi-directionnel."""

    def __init__(self, content: str, domaine: str = "general",
                 session_ref: str = None, keywords: list = None):
        self.id = str(uuid.uuid4())
        self.content = content
        self.domaine = domaine
        self.session_refs = [session_ref] if session_ref else []

        # Scoring
        self.severity_score = INITIAL_SEVERITY
        self.improvement_score = 0.0
        self.fix_count = 0
        self.first_detected = datetime.now().isoformat()
        self.last_corrected = None
        self.last_accessed = datetime.now().isoformat()

        # Métadonnées
        self.keywords = keywords or []
        self.status = "active"  # active | stale | eclipsed
        self.status_changed = datetime.now().isoformat()
        self.fix_history = []  # [(session_ref, timestamp)]

    def register_fix(self, session_ref: str = None):
        """Appelé quand ce problème est corrigé → scoring évolue."""
        self.fix_count += 1
        self.improvement_score = round(self.improvement_score + IMPROVEMENT_PER_FIX, 3)
        self.severity_score = round(max(0.1, self.severity_score - DECAY_SEVERITY_PER_FIX), 3)
        self.last_corrected = datetime.now().isoformat()
        self.last_accessed = datetime.now().isoformat()

        if session_ref:
            self.session_refs.append(session_ref)
            self.fix_history.append((session_ref, datetime.now().isoformat()))

        # Auto-éclipse si conquise
        if self.improvement_score >= MAX_LESSON_ECLIPSE:
            self.status = "eclipsed"
            self.status_changed = datetime.now().isoformat()

    @property
    def attention_priority(self) -> float:
        """Score d'attention : élevé = problème persistant."""
        return round(max(0, self.severity_score - self.improvement_score * ATTENTION_WEIGHT), 3)

    @property
    def lesson_value(self) -> float:
        """Valeur pédagogique : élevé = on a beaucoup appris."""
        return round(self.improvement_score * LESSON_WEIGHT, 3)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "content": self.content,
            "domaine": self.domaine,
            "session_refs": self.session_refs,
            "severity_score": self.severity_score,
            "improvement_score": self.improvement_score,
            "attention_priority": self.attention_priority,
            "lesson_value": self.lesson_value,
            "fix_count": self.fix_count,
            "first_detected": self.first_detected,
            "last_corrected": self.last_corrected,
            "last_accessed": self.last_accessed,
            "keywords": self.keywords,
            "status": self.status,
            "status_changed": self.status_changed,
            "fix_history": self.fix_history,
        }

    @classmethod
    def from_dict(cls, d: dict):
        a = cls.__new__(cls)
        a.id = d["id"]
        a.content = d["content"]
        a.domaine = d.get("domaine", "general")
        a.session_refs = d.get("session_refs", [])
        a.severity_score = d.get("severity_score", INITIAL_SEVERITY)
        a.improvement_score = d.get("improvement_score", 0.0)
        a.fix_count = d.get("fix_count", 0)
        a.first_detected = d.get("first_detected")
        a.last_corrected = d.get("last_corrected")
        a.last_accessed = d.get("last_accessed", datetime.now().isoformat())
        a.keywords = d.get("keywords", [])
        a.status = d.get("status", "active")
        a.status_changed = d.get("status_changed", a.first_detected)
        a.fix_history = d.get("fix_history", [])
        return a


class NegativeVault:
    """Cerveau dédié aux atomes négatifs. Fichier séparé du vault principal."""

    def __init__(self, path: str = None):
        self.path = Path(path) if path else NEGATIVE_PATH
        self.atoms: dict[str, NegativeAtom] = {}  # id → NegativeAtom
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                with open(self.path) as f:
                    data = json.load(f)
                raw = data.get("_negatives", data)
                for nid, nd in raw.items():
                    self.atoms[nid] = NegativeAtom.from_dict(nd)
            except Exception:
                pass

    def save(self):
        data = {
            "_version": "1.0",
            "_updated": datetime.now().isoformat(),
            "_stats": self.get_stats(),
            "_negatives": {nid: a.to_dict() for nid, a in self.atoms.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        tmp.rename(self.path)

    # ── CRUD ──

    def detect_or_update(self, content: str, domaine: str = "general",
                         session_ref: str = None, keywords: list = None) -> dict:
        """
        Détecte si un atome négatif existe déjà sur le sujet.
        Si oui → register_fix() (une correction de plus).
        Si non → crée un nouveau NegativeAtom.
        """
        # Chercher un existant
        existant = self._find_similar(content, domaine, keywords)

        if existant:
            old_sev = existant.severity_score
            old_imp = existant.improvement_score
            # Résurrection si eclipsed — l'erreur revient
            if existant.status == "eclipsed":
                existant.status = "active"
                existant.status_changed = datetime.now().isoformat()
                # Récurrence: la sévérité remonte (problème actif à nouveau)
                # mais l'improvement reste — on sait comment corriger
                existant.severity_score = round(min(1.0, existant.severity_score + 0.3), 3)
                existant.last_accessed = datetime.now().isoformat()
                if session_ref:
                    existant.session_refs.append(session_ref)
                self.save()
                return {
                    "action": "resurrected",
                    "atom_id": existant.id,
                    "severity_score": existant.severity_score,
                    "improvement_score": existant.improvement_score,
                    "attention_priority": existant.attention_priority,
                    "fix_count": existant.fix_count,
                }
            existant.register_fix(session_ref)
            self.save()
            return {
                "action": "corrected",
                "atom_id": existant.id,
                "severity_before": round(old_sev, 3),
                "severity_after": existant.severity_score,
                "improvement_score": existant.improvement_score,
                "fix_count": existant.fix_count,
                "attention_priority": existant.attention_priority,
            }

        # Nouveau problème
        atom = NegativeAtom(
            content=content,
            domaine=domaine,
            session_ref=session_ref,
            keywords=keywords,
        )
        self.atoms[atom.id] = atom
        self.save()
        return {
            "action": "created",
            "atom_id": atom.id,
            "severity_score": atom.severity_score,
            "attention_priority": atom.attention_priority,
            "domaine": domaine,
        }

    def _find_similar(self, content: str, domaine: str,
                      keywords: list = None) -> Optional[NegativeAtom]:
        """Cherche un atome négatif similaire par domaine + mots-clés + contenu.
        INCLUT les eclipsed — sinon les corrections après éclipse créent des doublons.
        FALLBACK SequenceMatcher si contenu identique à >70% (mots-clés/domaine différents)."""
        mots_contenu = set(re.findall(r'\b\w{4,}\b', content.lower()))
        mots_keywords = set(k.lower() for k in (keywords or []))

        best = None
        best_score = 0

        for atom in self.atoms.values():
            score = 0

            # Même domaine = +3
            if atom.domaine == domaine:
                score += 3

            # Mots du contenu
            atom_mots = set(re.findall(r'\b\w{4,}\b', atom.content.lower()))
            overlap_contenu = len(mots_contenu & atom_mots)
            score += overlap_contenu * 1.5

            # Mots-clés
            atom_keywords = set(k.lower() for k in (atom.keywords or []))
            overlap_kw = len(mots_keywords & atom_keywords)
            score += overlap_kw * 2

            # FALLBACK: SequenceMatcher si le contenu textuel est très similaire
            # même avec mots-clés/domaine différents (ex: mêmes mots mais ordre différent)
            if score < 3:
                from difflib import SequenceMatcher
                sim = SequenceMatcher(None, content.lower(), atom.content.lower()).ratio()
                if sim > 0.7:
                    score = max(score, sim * 5)  # 0.7→3.5, 0.8→4.0, 1.0→5.0

            if score > best_score:
                best_score = score
                best = atom

        if best_score >= 3:
            return best
        return None

    # ── SÉLECTION ──

    def get_attention_priorities(self, limit: int = 5, domaine: str = None) -> list:
        """Problèmes qui nécessitent le plus d'attention (persistants, peu corrigés)."""
        candidates = [a for a in self.atoms.values() if a.status == "active"]
        if domaine:
            candidates = [a for a in candidates if a.domaine == domaine]
        candidates.sort(key=lambda a: a.attention_priority, reverse=True)
        return [a.to_dict() for a in candidates[:limit]]

    def get_lessons(self, limit: int = 5, domaine: str = None) -> list:
        """Leçons apprises : problèmes les plus corrigés."""
        candidates = [a for a in self.atoms.values() if a.improvement_score > 0]
        if domaine:
            candidates = [a for a in candidates if a.domaine == domaine]
        candidates.sort(key=lambda a: a.lesson_value, reverse=True)
        return [a.to_dict() for a in candidates[:limit]]

    def get_relevant(self, query: str, limit: int = 3) -> list:
        """Atomes négatifs pertinents pour un contexte donné."""
        mots = set(re.findall(r'\b\w{4,}\b', query.lower()))
        scored = []
        for atom in self.atoms.values():
            if atom.status == "eclipsed":
                continue
            atom_mots = set(re.findall(r'\b\w{4,}\b', atom.content.lower()))
            overlap = len(mots & atom_mots)
            if overlap >= 2:
                # Score mix: pertinence + attention
                score = overlap * 0.5 + atom.attention_priority * 0.5
                scored.append((score, atom))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [a.to_dict() for _, a in scored[:limit]]

    # ── CYCLE DE VIE ──

    def decay(self):
        """Vieillissement : inactive → stale → eclipsed (mais jamais supprimé)."""
        now = datetime.now()
        changed = 0
        for atom in self.atoms.values():
            if atom.status == "eclipsed":
                continue
            last = atom.last_corrected or atom.first_detected
            try:
                last_dt = datetime.fromisoformat(last)
            except:
                last_dt = now
            days = (now - last_dt).days

            if atom.status == "active" and days >= STALE_AFTER_DAYS:
                atom.status = "stale"
                atom.status_changed = now.isoformat()
                changed += 1
            elif atom.status == "stale" and days >= ECLIPSE_AFTER_DAYS:
                atom.status = "eclipsed"
                atom.status_changed = now.isoformat()
                changed += 1
        if changed:
            self.save()
        return {"decayed": changed}

    def get_injection_string(self, query: str, max_atoms: int = 6) -> str:
        """Formatte les atomes négatifs pour injection dans le contexte."""
        lines = ["\n≡ CERVEAU NÉGATIF (NegativeVault) =="]

        # Attention (problèmes)
        attentions = self.get_attention_priorities(limit=3)
        for a in attentions:
            lines.append(
                f"  ⚠ ATTENTION [{a['domaine']}] "
                f"priorité={a['attention_priority']:.2f} "
                f"corrections={a['fix_count']} | "
                f"{a['content'][:100]}"
            )

        # Leçons (améliorations)
        lecons = self.get_lessons(limit=2)
        for a in lecons:
            lines.append(
                f"  ✓ LEÇON [{a['domaine']}] "
                f"amelioration={a['improvement_score']:.2f} "
                f"({a['fix_count']} corrections) | "
                f"{a['content'][:100]}"
            )

        if len(lines) == 1:
            return ""

        return "\n".join(lines)

    def get_stats(self) -> dict:
        active = sum(1 for a in self.atoms.values() if a.status == "active")
        stale = sum(1 for a in self.atoms.values() if a.status == "stale")
        eclipsed = sum(1 for a in self.atoms.values() if a.status == "eclipsed")
        total = len(self.atoms)

        avg_attention = 0.0
        avg_lesson = 0.0
        if total:
            avg_attention = sum(a.attention_priority for a in self.atoms.values()) / total
            avg_lesson = sum(a.lesson_value for a in self.atoms.values()) / total

        domains = {}
        for a in self.atoms.values():
            d = a.domaine
            domains[d] = domains.get(d, 0) + 1

        return {
            "total": total,
            "active": active,
            "stale": stale,
            "eclipsed": eclipsed,
            "avg_attention": round(avg_attention, 3),
            "avg_lesson": round(avg_lesson, 3),
            "domains": domains,
        }


# Singleton
negatives = NegativeVault()


if __name__ == "__main__":
    print("=== NegativeVault v1.0 ===")
    print(json.dumps(negatives.get_stats(), indent=2, ensure_ascii=False))

    # Test création
    r1 = negatives.detect_or_update(
        "Timeout API persistent sur les requêtes longues",
        domaine="reseau",
        session_ref="S1e1s1",
        keywords=["timeout", "api"]
    )
    print(f"\nCréation: {json.dumps(r1, indent=2)}")

    # Test correction (mêmes keywords + même domaine → doit détecter comme correction)
    r2 = negatives.detect_or_update(
        "Timeout API résolu avec retry pattern exponentiel après corrections",
        domaine="reseau",
        session_ref="S1e2s3",
        keywords=["timeout", "api", "retry"]  # ← overlap avec les keywords précédents
    )
    print(f"\nCorrection: {json.dumps(r2, indent=2)}")

    # Test sélection
    print(f"\nAttention priorities: {json.dumps(negatives.get_attention_priorities(limit=2), indent=2)}")
    print(f"\nInjection: {negatives.get_injection_string('timeout api')}")
    print(f"\nStats final: {json.dumps(negatives.get_stats(), indent=2)}")
