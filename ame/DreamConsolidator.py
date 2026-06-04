#!/usr/bin/env python3
"""
DreamConsolidator.py — Rêve nocturne : maintenance automatique du système.

Appelé par cron une fois par jour ou manuellement.
Fonctionne sur les DEUX cerveaux (positif + négatif).

Phases séquentielles :
  1. auto_decay vault positif        → active→stale→eclipsé
  2. compact + merge                 → fusion des similaires
  3. détection contradictions        → atomes CONFLIT
  4. clustering thématique           → représentant par cluster
  5. cross-domain linking            → ponts entre domaines
  6. NegativeVault decay             → vieillissement négatifs
  7. digestion des eclipsés          → atomes DIGEST

Zéro LLM, zéro dépendance externe.
"""
import json, re, math
from datetime import datetime
from pathlib import Path
from collections import Counter
from typing import Optional, List

VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")
NEG_PATH = Path("/home/horta/AME_Project/negatives_vault.json")
ARCHIVE_PATH = Path("/home/horta/AME_Project/_archive")


class DreamConsolidator:
    """Rêve nocturne — consolidation complète du système."""

    def __init__(self, verbose: bool = True):
        self.verbose = verbose
        self._vault = None
        self._negatives = None
        self._vi = None

    # ── Phase 1 : auto_decay vault positif ──

    def _decay_positif(self) -> dict:
        """Vieillissement : actif→stale→eclipsé."""
        if self.verbose:
            print("[RÊVE] Phase 1/7 : auto_decay vault positif...")
        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}
        r = vault.auto_decay()
        # Vérifier aussi les atomes tagués
        stats = vault.get_stats()
        if self.verbose:
            print(f"  → {r['decayed']} atomes vieillis | actifs: {stats.get('active', '?')}")
        return r

    # ── Phase 2 : compact + merge ──

    def _compact_positif(self, threshold: float = 0.65) -> dict:
        """Compact + merge des similaires."""
        if self.verbose:
            print(f"[RÊVE] Phase 2/7 : compact vault (seuil={threshold})...")
        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}
        r = vault.compact(merge_threshold=threshold)
        stats = vault.get_stats()
        if self.verbose:
            merges = r.get("merges", {})
            count = merges.get("count", 0)
            print(f"  → {count} merges | total atomes: {stats.get('total', '?')}")
        return r

    # ── Phase 3 : contradictions → atomes CONFLIT ──

    def _detect_contradictions(self, threshold: float = 0.5) -> dict:
        """Détecte les contradictions et crée des atomes CONFLIT."""
        if self.verbose:
            print(f"[RÊVE] Phase 3/7 : contradictions (seuil={threshold})...")

        from VectorIndex import VectorIndex
        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}

        vi = VectorIndex()
        atoms_list = [a for a in vault.vault.values()
                     if isinstance(a, dict) and "content" in a
                     and a.get("status") != "eclipsed"]
        if len(atoms_list) < 2:
            return {"pairs": 0}

        vi.build(atoms_list)
        pairs = vi.detect_contradictions(threshold=threshold)

        created = 0
        for p in pairs:
            # Créer un atome CONFLIT dans le vault
            conflict_id = f"conflict_{p['a_id'][:8]}_{p['b_id'][:8]}"
            if conflict_id in vault.vault:
                continue  # déjà existant
            vault.add_atom(
                content=f"CONFLIT: {p['a_content'][:80]} ↔ {p['b_content'][:80]}",
                source="dream_consolidator",
                tags=["conflict", "auto", f"sim={p['similarity']:.2f}"],
                metadata={
                    "type": "conflict",
                    "atom_a": p["a_id"],
                    "atom_b": p["b_id"],
                    "similarity": p["similarity"],
                    "detected": datetime.now().isoformat(),
                },
            )
            created += 1

        if self.verbose:
            print(f"  → {len(pairs)} paires détectées, {created} atomes CONFLIT créés")
        return {"pairs": len(pairs), "created": created}

    # ── Phase 4 : clustering thématique ──

    def _cluster(self, n_clusters: int = 5) -> dict:
        """Groupe les atomes par similarité TF-IDF, promeut le représentant."""
        if self.verbose:
            print(f"[RÊVE] Phase 4/7 : clustering (max {n_clusters} groupes)...")

        from VectorIndex import VectorIndex, TFIDF
        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}

        atoms_list = [a for a in vault.vault.values()
                     if isinstance(a, dict) and "content" in a
                     and a.get("status") not in ("eclipsed",)]
        if len(atoms_list) < 3:
            return {"clusters": 0}

        vi = VectorIndex()
        vi.build(atoms_list)

        # Récupérer les vecteurs TF-IDF
        vecs = []
        for aid, atom in vault.vault.items():
            if isinstance(atom, dict) and "content" in atom:
                content = atom.get("content", "")
                tags = " ".join(atom.get("tags", []))
                text = f"{content} {tags}"
                vecs.append((aid, text))

        # Simple clustering : grouper par mots-clés dominants
        clusters = {}
        for aid, text in vecs:
            tokens = [w for w in re.findall(r'\b\w{5,}\b', text.lower())
                     if w not in ("vault", "session", "contenu", "action", "atome")]
            top = Counter(tokens).most_common(3)
            key = tuple(w for w, _ in top[:2]) if top else ("general",)
            if key not in clusters:
                clusters[key] = []
            clusters[key].append(aid)

        # Filtrer les petits clusters, ne garder que les N + grands
        sorted_clusters = sorted(clusters.values(), key=len, reverse=True)
        stats = []
        for group in sorted_clusters[:n_clusters]:
            if len(group) < 2:
                continue
            # Représentant = atome avec le plus de contenu
            best = max(group, key=lambda aid: len(vault.vault[aid].get("content", "")))
            stats.append({
                "size": len(group),
                "representative": best[:12],
                "members": [a[:12] for a in group[:5]],
            })

        if self.verbose:
            print(f"  → {len(stats)} clusters (>{n_clusters} max)")
            for s in stats:
                print(f"    {s['size']} atomes → rep={s['representative']}")

        return {"clusters": len(stats), "biggest": max([s['size'] for s in stats], default=0)}

    # ── Phase 5 : cross-domain linking ──

    def _cross_domain_links(self, threshold: float = 0.35) -> dict:
        """Crée des ponts entre atomes de domaines différents."""
        if self.verbose:
            print(f"[RÊVE] Phase 5/7 : cross-domain (seuil={threshold})...")

        from VectorIndex import VectorIndex
        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}

        atoms_list = [a for a in vault.vault.values()
                     if isinstance(a, dict) and "content" in a
                     and a.get("status") != "eclipsed"]
        if len(atoms_list) < 3:
            return {"bridges": 0}

        vi = VectorIndex()
        vi.build(atoms_list)

        bridges = 0
        for i in range(len(atoms_list)):
            for j in range(i + 1, len(atoms_list)):
                a, b = atoms_list[i], atoms_list[j]
                tags_a = set(t.lower() for t in a.get("tags", []))
                tags_b = set(t.lower() for t in b.get("tags", []))
                # Pas de pont si même domaine
                if tags_a & tags_b:
                    continue
                # Calculer similarité
                v1 = vi.tfidf._tfidf[i]
                v2 = vi.tfidf._tfidf[j]
                sim = vi.tfidf.cosine_sim(v1, v2)
                if sim >= threshold:
                    # Créer un pont : tag partagé
                    for aid in (a.get("id"), b.get("id")):
                        if aid and aid in vault.vault:
                            tags = vault.vault[aid].setdefault("tags", [])
                            cross_tag = f"bridge:{b.get('id','?')[:8]}"
                            if cross_tag not in tags:
                                tags.append(cross_tag)
                    bridges += 1

        if bridges:
            vault.save()

        if self.verbose:
            print(f"  → {bridges} ponts cross-domain créés")
        return {"bridges": bridges}

    # ── Phase 6 : NegativeVault decay ──

    def _decay_negatifs(self) -> dict:
        """Vieillissement des atomes négatifs."""
        if self.verbose:
            print("[RÊVE] Phase 6/7 : decay NegativeVault...")
        nv = self._get_negative_vault()
        if not nv:
            return {"error": "negatives indisponible"}
        r = nv.decay()
        stats = nv.get_stats()
        if self.verbose:
            print(f"  → {r['decayed']} vieillis | actifs: {stats['active']}")
        return r

    # ── Phase 7 : digestion ──

    def _digest(self, min_for_digest: int = 5) -> dict:
        """
        Quand 5+ atomes eclipsés sur le même thème → 1 DIGEST.
        Les originaux partent en archive, le digest reste.
        """
        if self.verbose:
            print(f"[RÊVE] Phase 7/7 : digestion (seuil={min_for_digest})...")

        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}

        # Grouper les eclipsés par mots-clés
        eclipsed_groups = {}
        for aid, atom in vault.vault.items():
            if not isinstance(atom, dict) or "content" not in atom:
                continue
            if atom.get("status") != "eclipsed":
                continue
            mots = set(re.findall(r'\b\w{5,}\b', atom.get("content", "").lower()))
            # Grouper par mots principaux
            key = tuple(sorted(mots)[:3]) if len(mots) >= 3 else ("misc",)
            if key not in eclipsed_groups:
                eclipsed_groups[key] = []
            eclipsed_groups[key].append((aid, atom))

        digests = []
        for key, group in eclipsed_groups.items():
            if len(group) < min_for_digest:
                continue

            # Prendre le meilleur atome comme squelette
            best = max(group, key=lambda x: x[1].get("confidence", 0))
            best_id, best_atom = best

            # Fusionner les tags
            all_tags = []
            all_content = []
            for _, atom in group:
                all_tags.extend(atom.get("tags", []))
                all_content.append(atom.get("content", ""))

            # Créer le digest
            digest_content = f"[DIGEST {len(group)} atomes] " + " | ".join(
                c[:120] for c in all_content[:3]
            )
            if len(all_content) > 3:
                digest_content += f" [+{len(all_content)-3} autres]"

            vault.add_atom(
                content=digest_content,
                source="dream_digest",
                tags=list(set(all_tags + ["digested", "auto"])),
                confidence=best_atom.get("confidence", 0.5),
                metadata={
                    "type": "digest",
                    "source_count": len(group),
                    "digested_ids": [a[0] for a in group],
                    "digested_at": datetime.now().isoformat(),
                },
            )

            # Archiver les originaux
            self._archive_atoms([a[0] for a in group], vault)
            digests.append({
                "count": len(group),
                "digest_content": digest_content[:60],
                "archived": [a[0][:12] for a in group],
            })

        if self.verbose:
            print(f"  → {len(digests)} digests créés")
            for d in digests:
                print(f"    {d['count']} atomes → {d['digest_content'][:50]}")

        return {"digests": len(digests)}

    # ── Phase 7b : méta-digest (3+ digests fusionnés) ──

    def _meta_digest(self, min_meta: int = 3) -> dict:
        """
        Quand 3+ atomes DIGEST sur le même thème → 1 méta-digest.
        Montre l'évolution du système dans le temps.
        """
        if self.verbose:
            print(f"[RÊVE] Phase 7b : méta-digest (seuil={min_meta})...")

        vault = self._get_vault()
        if not vault:
            return {"error": "vault indisponible"}

        # Récupérer les DIGEST
        digests_list = [
            a for a in vault.vault.values()
            if isinstance(a, dict)
            and a.get("metadata", {}).get("type") == "digest"
        ]
        if len(digests_list) < min_meta:
            if self.verbose:
                print(f"  → pas assez de digests ({len(digests_list)}/{min_meta})")
            return {"meta_digests": 0, "digests_available": len(digests_list)}

        # Grouper par similarité de contenu
        groups = {}
        for a in digests_list:
            mots = set(re.findall(r'\b\w{5,}\b', a.get("content", "").lower()))
            key = tuple(sorted(mots)[:4]) if len(mots) >= 4 else ("misc",)
            if key not in groups:
                groups[key] = []
            groups[key].append(a)

        meta_count = 0
        for key, group in groups.items():
            if len(group) < min_meta:
                continue

            # Créer le méta-digest
            contents = [a.get("content", "")[:100] for a in group]
            meta_content = f"[META-DIGEST {len(group)} générations] " + " → ".join(contents[:3])
            if len(contents) > 3:
                meta_content += f" [+{len(contents)-3}]"
            meta_content += " | Évolution: connaissance distillée"

            vault.add_atom(
                content=meta_content,
                source="dream_meta_digest",
                tags=["meta_digest", "auto", "evolution"],
                confidence=0.9,
                metadata={
                    "type": "meta_digest",
                    "source_count": len(group),
                    "source_ids": [a.get("id") for a in group],
                    "created_at": datetime.now().isoformat(),
                },
            )

            # Archiver les digests fusionnés
            self._archive_atoms([a.get("id") for a in group if a.get("id")], vault)
            meta_count += 1

        if self.verbose:
            print(f"  → {meta_count} méta-digests créés")
        return {"meta_digests": meta_count}

    # ── Phase 8 : Dreaming — analyse santé MemoryDecay ──

    def _dreaming_health(self) -> dict:
        """Appelle MemoryDecay.run_dreaming() pour analyse santé non-destructive."""
        if self.verbose:
            print("[RÊVE] Phase 8 : analyse santé (MemoryDecay Dreaming)...")

        try:
            from MemoryDecay import MemDecay
            md = MemDecay()
            report = md.run_dreaming()
            if self.verbose:
                h = report.get("health", {})
                print(f"  → Santé: {h.get('score','?')}/100 "
                      f"(fraîcheur={h.get('freshness','?')}, "
                      f"intégrité={h.get('integrity','?')})")
                if report.get("needs_attention"):
                    print(f"  ⚠ Attention nécessaire: {report.get('redundant_pairs',0)} paires redondantes")
            return report
        except Exception as e:
            return {"error": str(e)}

    def _archive_atoms(self, ids: list, vault):
        """Déplace des atomes vers l'archive du système."""
        archive_dir = ARCHIVE_PATH
        archive_dir.mkdir(parents=True, exist_ok=True)

        archive_file = archive_dir / "digested_atoms.json"
        existing = []
        if archive_file.exists():
            try:
                existing = json.loads(archive_file.read_text())
            except:
                pass

        for aid in ids:
            if aid in vault.vault:
                existing.append(vault.vault[aid])
                del vault.vault[aid]

        archive_file.write_text(json.dumps(existing, indent=2, ensure_ascii=False))
        vault._rebuild_roots()
        vault.save()

    # ── Lancement du rêve complet ──

    def dream(self, merge_threshold: float = 0.65,
              contradiction_threshold: float = 0.5,
              cross_domain_threshold: float = 0.35,
              min_for_digest: int = 5,
              n_clusters: int = 5) -> dict:
        """
        Lance le rêve complet — toutes les phases en séquence.
        Chaque phase est try/except → une qui échoue ne bloque pas les autres.
        """
        if self.verbose:
            print(f"\n{'='*55}")
            print(f"  🌙 RÊVE NOCTURNE — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
            print(f"{'='*55}")

        results = {}

        phases = [
            ("decay_positif", self._decay_positif),
            ("compact", lambda: self._compact_positif(merge_threshold)),
            ("contradictions", lambda: self._detect_contradictions(contradiction_threshold)),
            ("clustering", self._cluster),
            ("cross_domain", lambda: self._cross_domain_links(cross_domain_threshold)),
            ("decay_negatifs", self._decay_negatifs),
            ("digestion", lambda: self._digest(min_for_digest)),
            ("meta_digest", self._meta_digest),
            ("dreaming_health", self._dreaming_health),
        ]

        for phase_name, phase_fn in phases:
            try:
                results[phase_name] = phase_fn()
            except Exception as e:
                results[phase_name] = {"error": str(e)}
                if self.verbose:
                    print(f"  ⚠ Phase {phase_name} échouée: {e}")

        if self.verbose:
            print(f"{'='*55}")
            print(f"  ✅ RÊVE TERMINÉ")
            print(f"{'='*55}\n")

        results["timestamp"] = datetime.now().isoformat()
        return results

    # ── Utilitaires ──

    def _get_vault(self):
        from VaultArborescent import VaultArborescent
        if self._vault is None:
            self._vault = VaultArborescent(str(VAULT_PATH))
        return self._vault

    def _get_negative_vault(self):
        from NegativeVault import NegativeVault
        if self._negatives is None:
            self._negatives = NegativeVault(str(NEG_PATH))
        return self._negatives

    def get_status(self) -> dict:
        vault = self._get_vault()
        nv = self._get_negative_vault()
        return {
            "vault_positif": vault.get_stats() if vault else {"total": 0},
            "vault_negatif": nv.get_stats() if nv else {"total": 0},
        }


if __name__ == "__main__":
    import sys
    verbose = "--quiet" not in sys.argv

    if "--status" in sys.argv:
        print("=== DREAM CONSOLIDATOR — STATUS ===")
        d = DreamConsolidator(verbose=verbose)
        print(json.dumps(d.get_status(), indent=2, ensure_ascii=False))
    else:
        d = DreamConsolidator(verbose=verbose)
        result = d.dream()
        print(json.dumps(result, indent=2, ensure_ascii=False))
