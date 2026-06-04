#!/usr/bin/env python3
"""
VaultArborescent.py — Vault arbre hiérarchique avec cycle de vie + gatekeeper.

Cycle de vie atome:
  draft → review → approved → active → stale → eclipsed
                                     ↑_________________|
                                   (re-activation possible)

Gatekeeper: SHA256 integrity + verrouillage avant écriture.
"""
import json, uuid, hashlib, shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict

MAX_DEPTH = 10
VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")
ARCHIVE_PATH = Path("/home/horta/AME_Project/_archive/eclipsed_atoms.json")
ARCHIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
GATEKEEPER_PATH = Path("/mnt/d/AEGIS_MEMORY/.gatekeeper")
GATEKEEPER_PATH.mkdir(parents=True, exist_ok=True)

# ---- Cycle de vie ----
LIFECYCLE_STATES = ["draft", "review", "approved", "active", "stale", "eclipsed"]
VALID_TRANSITIONS = {
    "draft": ["review"],
    "review": ["approved", "draft"],     # approuvé ou retour en draft
    "approved": ["active", "draft"],      # activé ou révision
    "active": ["stale", "active"],        # vieillit naturellement
    "stale": ["active", "eclipsed"],      # réactivation ou retraite
    "eclipsed": ["active"],               # peut être ressuscité
}
# Temps avant passage stale (en jours)
STALE_AFTER_DAYS = 14
ECLIPSE_AFTER_DAYS = 60


class Gatekeeper:
    """HMAC/SHA256 integrity avant écriture vault."""
    @staticmethod
    def hash_atom(atom: dict) -> str:
        """Calcule le SHA256 du contenu et métadonnées."""
        content = atom.get("content", "")
        tags = json.dumps(atom.get("tags", []), sort_keys=True)
        source = atom.get("source", "")
        raw = f"{content}:{tags}:{source}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    @staticmethod
    def check_doublon(vault: dict, content: str) -> bool:
        """Vérifie si un contenu similaire existe déjà (via hash)."""
        new_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        for aid, atom in vault.items():
            if not isinstance(atom, dict) or "content" not in atom:
                continue
            existing_hash = hashlib.sha256(atom["content"].encode("utf-8")).hexdigest()[:16]
            if new_hash == existing_hash:
                return True
        return False

    @staticmethod
    def save_integrity_log(action: str, atom_id: str, hash_val: str):
        """Logge l'intégrité de chaque écriture."""
        log_path = GATEKEEPER_PATH / "integrity.jsonl"
        entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "atom_id": atom_id,
            "hash": hash_val,
        }
        with open(log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")


class VaultArborescent:
    """Vault avec arbre hiérarchique, cycle de vie, gatekeeper."""
    def __init__(self, path: str = None):
        self.path = Path(path) if path else VAULT_PATH
        self.vault = {}      # {uuid: atom}
        self.roots = set()   # set of root UUIDs
        self.rejects = []    # [{proposal_id, reason, timestamp}]
        self.version = "7.1"
        if path or self.path.exists():
            self.load(str(self.path))

    def load(self, path: str):
        self.path = Path(path)
        if self.path.exists():
            with open(self.path) as f:
                data = json.load(f)
            self.version = data.get("_version", "7.1")
            self.vault = data.get("_vault", data)
            self.roots = set(data.get("_roots", []))
            if not self.roots and self.vault:
                self._rebuild_roots()
            # Migrer les atomes sans status
            self._migrate_lifecycle()
            # Fix orphelins silencieux (parent mort)
            if self._fix_orphans():
                self.save()  # persister la correction

    def save(self, path: str = None):
        p = Path(path) if path else self.path
        data = {
            "_version": self.version,
            "_roots": list(self.roots),
            "_updated": datetime.now().isoformat(),
            "_vault": self.vault
        }
        p.parent.mkdir(parents=True, exist_ok=True)
        # Sauvegarde atomique (écrit dans temp puis rename)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        tmp.rename(p)

    # ---- Cycle de vie ----

    def _migrate_lifecycle(self):
        """Migre state→status et calcule l'état dérivé basé sur les données."""
        changed = False
        now = datetime.now()
        for aid, atom in self.vault.items():
            if not isinstance(atom, dict) or "content" not in atom:
                continue

            # Migration state→status (ancien schéma)
            if "state" in atom and "status" not in atom:
                old_state = atom.pop("state")
                status_map = {
                    "unknown": "active",
                    "active": "active",
                    "stale": "stale",
                    "eclipsed": "eclipsed",
                    "draft": "draft",
                    "review": "review",
                    "approved": "approved",
                }
                atom["status"] = status_map.get(old_state, "active")
                changed = True

            # Si toujours pas de status
            if "status" not in atom:
                atom["status"] = "active"
                changed = True

            # Calculer l'état dérivé depuis last_accessed
            last_access = atom.get("last_accessed", atom.get("accessed", atom.get("timestamp", "")))
            atom["last_accessed"] = last_access  # normaliser
            if last_access:
                try:
                    last_dt = datetime.fromisoformat(last_access)
                    days = (now - last_dt).days
                    status = atom["status"]
                    if status == "active" and days >= STALE_AFTER_DAYS:
                        atom["status"] = "stale"
                        changed = True
                    elif status == "active" and days >= ECLIPSE_AFTER_DAYS:
                        atom["status"] = "eclipsed"
                        changed = True
                except:
                    pass

            # Normaliser les champs manquants
            atom["access_count"] = atom.get("access_count", 0)
            atom["status_changed"] = atom.get("status_changed", now.isoformat())

        if changed:
            self.save()

    def set_status(self, atom_id: str, new_status: str) -> dict:
        """Change le status d'un atome avec validation de transition."""
        if atom_id not in self.vault:
            return {"success": False, "reason": "atome introuvable"}
        atom = self.vault[atom_id]
        current = atom.get("status", "draft")
        if new_status not in VALID_TRANSITIONS.get(current, []):
            return {
                "success": False,
                "reason": f"transition invalide: {current} → {new_status}",
                "valid": VALID_TRANSITIONS.get(current, []),
            }
        atom["status"] = new_status
        atom["status_changed"] = datetime.now().isoformat()
        self.save()
        return {"success": True, "atom_id": atom_id, "status": new_status}

    def auto_decay(self):
        """Vieillissement automatique: active→stale→eclipsed selon le temps."""
        now = datetime.now()
        changed = 0
        for aid, atom in self.vault.items():
            if not isinstance(atom, dict) or "content" not in atom:
                continue
            status = atom.get("status", "active")
            last_access = atom.get("last_accessed", atom.get("timestamp", ""))
            try:
                last_dt = datetime.fromisoformat(last_access) if last_access else now
            except: last_dt = now
            days = (now - last_dt).days
            if status == "active" and days >= STALE_AFTER_DAYS:
                atom["status"] = "stale"
                atom["status_changed"] = now.isoformat()
                changed += 1
            elif status == "stale" and days >= ECLIPSE_AFTER_DAYS:
                atom["status"] = "eclipsed"
                atom["status_changed"] = now.isoformat()
                changed += 1
        if changed:
            self.save()
        return {"decayed": changed}

    def access(self, atom_id: str):
        """Marque un accès → reset le compteur de vieillissement."""
        if atom_id in self.vault:
            atom = self.vault[atom_id]
            atom["last_accessed"] = datetime.now().isoformat()
            atom["access_count"] = atom.get("access_count", 0) + 1
            # Réactiver si stale
            if atom.get("status") in ("stale", "eclipsed"):
                self.set_status(atom_id, "active")

    def archive_eclipsed(self, days: int = 90) -> dict:
        """Déplace les atomes eclipsés de +90j vers archive.
        Le vault reste lean: les eclipsed partent en _archive/."""
        now = datetime.now()
        archived = []
        to_delete = []
        for aid, atom in list(self.vault.items()):
            if not isinstance(atom, dict) or atom.get("status") != "eclipsed":
                continue
            changed = atom.get("status_changed", atom.get("timestamp", ""))
            try:
                changed_dt = datetime.fromisoformat(changed) if changed else now
            except: changed_dt = now
            if (now - changed_dt).days >= days:
                archived.append(atom)
                to_delete.append(aid)
        if not archived:
            return {"archived": 0}
        # Lire archive existante
        existing = []
        if ARCHIVE_PATH.exists():
            try:
                existing = json.loads(ARCHIVE_PATH.read_text())
            except: pass
        existing.extend(archived)
        ARCHIVE_PATH.write_text(json.dumps(existing, indent=2, ensure_ascii=False))
        # Supprimer du vault
        for aid in to_delete:
            pid = self.vault[aid].get("parent_id")
            if pid and pid in self.vault:
                self.vault[pid]["children"] = [c for c in self.vault[pid]["children"] if c != aid]
            self.roots.discard(aid)
            del self.vault[aid]
        self._rebuild_roots()
        self.save()
        return {"archived": len(archived), "kept": len(self.vault)}

    def compact(self, merge_threshold: float = 0.65) -> dict:
        """Ménage complet: decay → archive eclipsed → merge.
        Les enfants des atomes absorbés sont reassignés à l'atome gardé.
        Appel automatique après chaque N cycles."""
        result = {}
        result["decay"] = self.auto_decay()
        result["archive"] = self.archive_eclipsed()
        # Merge si VectorIndex dispo
        try:
            from VectorIndex import VectorIndex
            vi = VectorIndex()
            atoms_list = [a for a in self.vault.values() if isinstance(a, dict) and "content" in a]
            vi.build(atoms_list)
            merges = vi.merge_similar(threshold=merge_threshold)
            if merges:
                # Appliquer les merges: garder le kept, supprimer l'absorbed
                merged_count = 0
                for m in merges:
                    kept = m["kept_id"]
                    absorbed = m["absorbed_id"]
                    if absorbed in self.vault:
                        # Reassigner les enfants de l'absorbé au gardé
                        absorbed_atom = self.vault[absorbed]
                        for child_id in list(absorbed_atom.get("children", [])):
                            if child_id in self.vault:
                                self.attach_child(kept, child_id)
                        del self.vault[absorbed]
                        merged_count += 1
                self._rebuild_roots()
                self.save()
                result["merges"] = {"count": merged_count, "threshold": merge_threshold}
                result["orphans_fixed"] = True
            else:
                result["merges"] = {"count": 0}
        except Exception as e:
            result["merges"] = {"error": str(e)}
        # Rattrapage orphelins
        r = self._fix_orphans()
        if r:
            result["orphans_fixed"] = r
            self.save()
        return result

    def _fix_orphans(self) -> int:
        """Tout atome avec parent_id mort devient root.
        Nettoie aussi les enfants fantômes (child_id absent du vault).
        Retourne le nombre d'orphelins fixés + enfants fantômes nettoyés."""
        fixed = 0
        for aid, atom in list(self.vault.items()):
            # Parent mort → l'atome devient root
            pid = atom.get("parent_id")
            if pid and pid not in self.vault and pid is not None:
                atom["parent_id"] = None
                self.roots.add(aid)
                fixed += 1

            # Enfants fantômes → purge des child IDs introuvables
            if "children" in atom and isinstance(atom["children"], list):
                before = len(atom["children"])
                atom["children"] = [c for c in atom["children"] if c in self.vault]
                if len(atom["children"]) < before:
                    fixed += 1

        if fixed:
            self._rebuild_roots()
        return fixed

    # ---- Gatekeeper ----

    def _gatekeep(self, atom: dict) -> dict:
        """Valide l'intégrité avant insertion."""
        content = atom.get("content", "")
        # Anti-doublon
        if Gatekeeper.check_doublon(self.vault, content):
            return {"accepted": False, "reason": "doublon hash"}
        # Hash
        h = Gatekeeper.hash_atom(atom)
        atom["_integrity_hash"] = h
        Gatekeeper.save_integrity_log("create", atom.get("id", "?"), h)
        return {"accepted": True}

    # ---- CRUD avec cycle de vie ----

    def add_atom(self, content: str, source: str,
                 parent_id: str = None, confidence: float = 1.0,
                 tags: list = None, metadata: dict = None) -> dict:
        """Ajoute un atome avec gatekeeper + cycle de vie."""
        aid = str(uuid.uuid4())
        now = datetime.now().isoformat()
        atom = {
            "id": aid,
            "content": content,
            "source": source,
            "parent_id": parent_id if parent_id else None,
            "children": [],
            "confidence": confidence,
            "tags": tags or [],
            "status": "draft",
            "status_changed": now,
            "access_count": 0,
            "last_accessed": now,
            "timestamp": now,
            "metadata": metadata or {}
        }
        # Gatekeeper
        gk = self._gatekeep(atom)
        if not gk["accepted"]:
            return {"accepted": False, "reason": gk["reason"], "atom_id": None}

        self.vault[aid] = atom
        if parent_id and parent_id in self.vault:
            if aid not in self.vault[parent_id]["children"]:
                self.vault[parent_id]["children"].append(aid)
            self.roots.discard(aid)
        else:
            self.roots.add(aid)
        self.save()
        return {"accepted": True, "atom_id": aid, "status": "draft"}

    def attach_child(self, parent_id: str, child_id: str) -> bool:
        if parent_id not in self.vault or child_id not in self.vault:
            return False
        old_parent = self.vault[child_id].get("parent_id")
        if old_parent and old_parent in self.vault:
            self.vault[old_parent]["children"] = [
                c for c in self.vault[old_parent]["children"] if c != child_id
            ]
        self.vault[child_id]["parent_id"] = parent_id
        if child_id not in self.vault[parent_id]["children"]:
            self.vault[parent_id]["children"].append(child_id)
        self.roots.discard(child_id)
        self.save()
        return True

    def get_lineage(self, atom_id: str) -> list:
        chain = []
        current = atom_id
        for _ in range(MAX_DEPTH):
            if current not in self.vault:
                break
            chain.append(self.vault[current])
            current = self.vault[current].get("parent_id")
            if not current:
                break
        return chain

    def get_subtree(self, atom_id: str) -> dict:
        if atom_id not in self.vault:
            return {}
        result = {atom_id: self.vault[atom_id]}
        for cid in self.vault[atom_id].get("children", []):
            result.update(self.get_subtree(cid))
        return result

    def get_roots(self) -> list:
        return [self.vault[r] for r in self.roots if r in self.vault]

    # ---- Validation des propositions SmartFilter ----

    def validate_proposal(self, proposal: dict) -> dict:
        content = proposal.get("content", "").strip()
        if not content or len(content) < 10:
            return self._reject(proposal, "contenu trop court")
        conf = proposal.get("confidence", 0.5)
        if conf < 0.3:
            return self._reject(proposal, f"confiance trop basse ({conf:.2f})")

        parent_candidate = proposal.get("parent_candidate")
        if parent_candidate and parent_candidate not in self.vault:
            parent_candidate = None

        # add_atom avec gatekeeper
        now = datetime.now().isoformat()
        result = self.add_atom(
            content=content,
            source=proposal.get("source", "smartfilter"),
            parent_id=parent_candidate,
            confidence=conf,
            tags=["smartfilter", "auto"] + proposal.get("keywords", []),
            metadata={
                "proposal_id": proposal.get("proposal_id"),
                "ref_session": proposal.get("ref_session"),
            }
        )
        if result["accepted"]:
            # Auto-promote draft→review
            self.set_status(result["atom_id"], "review")
            return {"accepted": True, "atom_id": result["atom_id"],
                    "status": "review", "reason": proposal.get("reason", "")}
        else:
            return self._reject(proposal, result.get("reason", "gatekeeper refus"))

    def _reject(self, proposal: dict, reason: str) -> dict:
        self.rejects.append({
            "proposal_id": proposal.get("proposal_id"),
            "reason": reason,
            "timestamp": datetime.now().isoformat(),
            "content_preview": proposal.get("content", "")[:100]
        })
        return {"accepted": False, "atom_id": None, "reason": reason}

    def promote_batch(self, from_status: str, to_status: str,
                      min_confidence: float = 0.6) -> int:
        """Promote tous les atomes d'un status à un autre."""
        count = 0
        for aid, atom in self.vault.items():
            if not isinstance(atom, dict) or "content" not in atom:
                continue
            if atom.get("status") == from_status and atom.get("confidence", 0) >= min_confidence:
                r = self.set_status(aid, to_status)
                if r["success"]:
                    count += 1
        return count

    def get_stats(self) -> dict:
        counts = {"total": 0}
        for state in LIFECYCLE_STATES:
            counts[state] = 0
        for aid, atom in self.vault.items():
            if not isinstance(atom, dict) or "content" not in atom:
                continue
            counts["total"] += 1
            s = atom.get("status", "active")
            counts[s] = counts.get(s, 0) + 1
        counts["roots"] = len(self.roots)
        counts["rejects"] = len(self.rejects)
        return counts

    def _rebuild_roots(self):
        children_ids = set()
        for aid, atom in self.vault.items():
            pid = atom.get("parent_id")
            if pid and pid in self.vault:
                children_ids.add(aid)
        self.roots = set(self.vault.keys()) - children_ids


if __name__ == "__main__":
    vault = VaultArborescent()
    print("=== VAULT V7.1 — CYCLE DE VIE + GATEKEEPER ===")
    print(json.dumps(vault.get_stats(), indent=2))
    print(f"Version: {vault.version}")
    # Test auto-decay
    d = vault.auto_decay()
    print(f"Auto-decay: {d}")