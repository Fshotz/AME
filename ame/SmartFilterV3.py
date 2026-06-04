#!/usr/bin/env python3
"""
SmartFilterV3.py — Pré-filtre léger. Propose au vault, ne décide pas.
Scanne sessions_brutes → envoie propositions à VaultArborescent.
"""
import json, uuid
from datetime import datetime
from pathlib import Path
from difflib import SequenceMatcher

RAW_DIR = Path("/mnt/d/AEGIS_MEMORY/sessions_brutes")
PROP_DIR = Path("/home/horta/AME_Project/version_sandbox/smartfilter/proposals")
PROP_DIR.mkdir(parents=True, exist_ok=True)

class SmartFilterV3:
    """Light pre-filter. Sends proposals to Vault. Never decides."""

    # Mots qui justifient une proposition (pas un jugement final)
    SIGNAL_KW = [
        "règle", "regle", "architecture", "decision", "correction", "lecon",
        "bug", "fix", "config", "design", "workflow", "méthode", "methode",
        "api", "securite", "sécurité", "conclusion", "lesson", "important",
        "créé", "ajouté", "modifié", "supprimé", "insight", "trend",
        "priorité", "plan", "objectif", "changement", "amelioration",
        "version", "migration", "upgrade", "refactor",
    ]

    @staticmethod
    def scan_line(line: str, line_num: int, source_file: str) -> list:
        """Analyse UNE ligne de session brute. Retourne 0 ou 1 proposition."""
        try:
            entry = json.loads(line)
        except:
            return []
        text = (entry.get("summary", "") + " " + entry.get("action", "")).lower()
        # Compte les mots-signaux
        score = sum(1 for kw in SmartFilterV3.SIGNAL_KW if kw in text)
        if score < 1:
            return []
        content = entry.get("summary", entry.get("action", ""))
        if len(content) < 15:
            return []
        found_kw = [kw for kw in SmartFilterV3.SIGNAL_KW if kw in text]
        return [{
            "proposal_id": str(uuid.uuid4()),
            "ref_session": f"{source_file}:{line_num}",
            "source_file": source_file,
            "source_line": line_num,
            "content": content[:500],
            "action": entry.get("action", ""),
            "timestamp": entry.get("timestamp", datetime.now().isoformat()),
            "confidence": round(score / max(len(found_kw), 1), 2),
            "reason": f"signaux: {', '.join(found_kw[:3])}",
            "tags_guess": found_kw[:2],
        }]

    @staticmethod
    def scan_all() -> list:
        """Scanne tous les JSONL → retourne toutes les propositions brutes."""
        all_props = []
        for f in sorted(RAW_DIR.glob("raw_actions_*.jsonl")):
            with open(f) as fh:
                for i, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line:
                        continue
                    props = SmartFilterV3.scan_line(line, i, f.name)
                    all_props.extend(props)
        return all_props

    @staticmethod
    def save_proposals(props: list):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = PROP_DIR / f"proposals_{ts}.json"
        with open(path, "w") as f:
            json.dump(props, f, indent=2, ensure_ascii=False)
        return path

    @staticmethod
    def load_latest() -> list:
        files = sorted(PROP_DIR.glob("proposals_*.json"))
        if not files:
            return []
        with open(files[-1]) as f:
            return json.load(f)

if __name__ == "__main__":
    props = SmartFilterV3.scan_all()
    path = SmartFilterV3.save_proposals(props)
    print(f"SmartFilterV3: {len(props)} proposals -> {path}")
