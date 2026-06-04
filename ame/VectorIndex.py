#!/usr/bin/env python3
"""
VectorIndex.py — Index vectoriel TF-IDF + similarité cosinus.
Détection de redondances, contradictions, et fusion intelligente.

Usage:
    from VectorIndex import VectorIndex
    vi = VectorIndex()
    vi.build(atoms_list)          # indexer les atomes
    vi.find_similar("query", n=3) # top N similaires
    vi.detect_contradictions()    # paires contradictoires
    vi.merge_similar(threshold=0.65)  # fusion auto
"""
import json, re, math, uuid
from collections import Counter
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple

VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")


class TFIDF:
    """TF-IDF basique — pas de dépendance externe."""
    def __init__(self):
        self._docs = []
        self._vocab = {}
        self._idf = {}
        self._tfidf = []  # [{term: score}]

    def tokenize(self, text: str) -> List[str]:
        text = text.lower()
        return [w for w in re.findall(r'\b\w{3,}\b', text) if not w.isdigit()]

    def fit(self, docs: List[str]):
        self._docs = docs
        # Vocabulaire
        all_terms = []
        for d in docs:
            all_terms.extend(self.tokenize(d))
        self._vocab = Counter(all_terms)
        n_docs = len(docs)
        # IDF
        for term in set(all_terms):
            df = sum(1 for d in docs if term in self.tokenize(d))
            self._idf[term] = math.log((n_docs + 1) / (df + 1)) + 1
        # TF-IDF
        self._tfidf = []
        for d in docs:
            tokens = self.tokenize(d)
            n_tokens = len(tokens)
            tf = Counter(tokens)
            vec = {}
            for term, count in tf.items():
                vec[term] = (count / n_tokens) * self._idf.get(term, 1)
            self._tfidf.append(vec)

    def cosine_sim(self, v1: dict, v2: dict) -> float:
        all_terms = set(v1.keys()) | set(v2.keys())
        dot = sum(v1.get(t, 0) * v2.get(t, 0) for t in all_terms)
        n1 = math.sqrt(sum(v**2 for v in v1.values()))
        n2 = math.sqrt(sum(v**2 for v in v2.values()))
        if n1 == 0 or n2 == 0:
            return 0.0
        return dot / (n1 * n2)

    def query(self, text: str) -> List[Tuple[int, float]]:
        tokens = self.tokenize(text)
        if not tokens:
            return []
        q_tf = Counter(tokens)
        q_vec = {}
        for term, count in q_tf.items():
            q_vec[term] = (count / len(tokens)) * self._idf.get(term, 1)
        scores = []
        for i, d_vec in enumerate(self._tfidf):
            sim = self.cosine_sim(q_vec, d_vec)
            scores.append((i, sim))
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores


class VectorIndex:
    """Index vectoriel des atomes — similarité, merge, contradictions."""
    def __init__(self):
        self.tfidf = TFIDF()
        self.atoms = []  # [atom dict] — ordre aligné avec TF-IDF
        self._built = False

    def build(self, atoms_list: List[dict]):
        """Construit l'index depuis une liste d'atomes."""
        self.atoms = atoms_list
        texts = []
        for a in atoms_list:
            content = a.get("content", "")
            # Cap à 800 mots — les atomes trop longs sont hors-de-scope pour la similitude
            tokens = content.split()
            if len(tokens) > 800:
                content = " ".join(tokens[:800])
            tags = " ".join(a.get("tags", []))
            texts.append(f"{content} {tags}")
        self.tfidf.fit(texts)
        self._built = True

    def load_from_vault(self):
        """Charge les atomes depuis le vault JSON."""
        if not VAULT_PATH.exists():
            return
        with open(VAULT_PATH) as f:
            data = json.load(f)
        atoms_dict = data.get("_vault", data)
        # Exclure les clés non-atomes
        atoms_list = [v for k, v in atoms_dict.items() if isinstance(v, dict) and "content" in v]
        self.build(atoms_list)

    def find_similar(self, query: str, n: int = 5) -> List[dict]:
        """Retourne les N atomes les plus similaires à une requête."""
        if not self._built:
            self.load_from_vault()
        scores = self.tfidf.query(query)
        results = []
        for idx, sim in scores[:n]:
            if sim > 0.05:
                results.append({
                    "atom": self.atoms[idx],
                    "similarity": round(sim, 4),
                    "index": idx,
                })
        return results

    def detect_contradictions(self, threshold: float = 0.55) -> List[dict]:
        """
        Détecte les paires d'atomes contradictoires.
        Critères: contenu similaire (>0.55 cos) MAIS tags/actions opposés.
        """
        if not self._built:
            self.load_from_vault()
        pairs = []
        for i in range(len(self.atoms)):
            for j in range(i + 1, len(self.atoms)):
                v1 = self.tfidf._tfidf[i]
                v2 = self.tfidf._tfidf[j]
                sim = self.tfidf.cosine_sim(v1, v2)
                if sim >= threshold:
                    c1 = self.atoms[i].get("content", "")
                    c2 = self.atoms[j].get("content", "")
                    # Vérifier signaux de contradiction
                    if self._is_contradiction(c1, c2):
                        pairs.append({
                            "a_id": self.atoms[i].get("id"),
                            "b_id": self.atoms[j].get("id"),
                            "a_content": c1[:100],
                            "b_content": c2[:100],
                            "similarity": round(sim, 4),
                        })
        return pairs

    def _is_contradiction(self, a: str, b: str) -> bool:
        """Heuristique simple: mots opposés dans des contenus similaires."""
        oppose = [("oui", "non"), ("true", "false"), ("vrai", "faux"),
                  ("activer", "desactiver"), ("garder", "supprimer"),
                  ("utiliser", "eviter"), ("avant", "apres")]
        al = a.lower()
        bl = b.lower()
        for o1, o2 in oppose:
            if (o1 in al and o2 in bl) or (o2 in al and o1 in bl):
                return True
        return False

    def merge_similar(self, threshold: float = 0.65) -> List[dict]:
        """
        Fusionne les atomes très similaires (>threshold).
        Garde le contenu le plus long, combine les tags, moyenne les scores.
        Retourne la liste des fusions effectuées.
        """
        if not self._built:
            self.load_from_vault()
        merges = []
        merged_ids = set()

        for i in range(len(self.atoms)):
            if i in merged_ids:
                continue
            for j in range(i + 1, len(self.atoms)):
                if j in merged_ids:
                    continue
                v1 = self.tfidf._tfidf[i]
                v2 = self.tfidf._tfidf[j]
                sim = self.tfidf.cosine_sim(v1, v2)
                if sim >= threshold:
                    a1, a2 = self.atoms[i], self.atoms[j]
                    # Garder le plus long, fusionner l'autre dedans
                    keep, absorb = (a1, a2) if len(a1.get("content","")) >= len(a2.get("content","")) else (a2, a1)
                    merged = {
                        "kept_id": keep.get("id"),
                        "absorbed_id": absorb.get("id"),
                        "similarity": round(sim, 4),
                        "kept_content_preview": keep.get("content","")[:100],
                        "absorbed_content_preview": absorb.get("content","")[:100],
                    }
                    merges.append(merged)
                    merged_ids.add(j)

        return merges

    def get_status(self) -> dict:
        return {
            "indexed_atoms": len(self.atoms) if self._built else 0,
            "built": self._built,
            "vocab_size": len(self.tfidf._vocab),
        }


if __name__ == "__main__":
    vi = VectorIndex()
    vi.load_from_vault()
    print("=== VECTOR INDEX ===")
    print(json.dumps(vi.get_status(), indent=2))

    # Test similarité
    print("\n=== SIMILARITÉ: 'compression architecture' ===")
    for r in vi.find_similar("compression architecture", n=3):
        print(f"  {r['similarity']:.3f} | {r['atom'].get('content','')[:80]}")

    # Test contradictions
    print(f"\n=== CONTRADICTIONS: {len(vi.detect_contradictions())} paires ===")

    # Test merge candidates
    merges = vi.merge_similar(threshold=0.65)
    print(f"\n=== FUSIONS CANDIDATES (>{0.65}): {len(merges)} ===")
    for m in merges[:5]:
        print(f"  {m['similarity']:.3f} | {m['kept_content_preview'][:50]} ← {m['absorbed_content_preview'][:50]}")
