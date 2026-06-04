#!/usr/bin/env python3
"""
Compres.py — Compression automatique avec sessions/etapes/saves.
Tout est traqué: plans, outils, texte, décisions.

Référence: S{session}e{etape}s{sauvegarde}
  - Nouvel objectif → S+1. Nouvelle phase → e+1. 10 actions → s+1.

USAGE (automatique — l'agent appelle ces méthodes):
    from Compres import compres  # singleton
    compres.new_session("Analyser le module X")
    compres.new_step("Phase 1: audit")
    # ... plans, tools, textes sont loggés automatiquement
    # Compression auto toutes les 10 actions
    compres.search("module X")  # retrouve par contenu
"""
import os, json, uuid, re, time
from datetime import datetime
from pathlib import Path
from typing import Optional, List

# CycleOrchestrator — bridge organique (try/except, 0 régression)
CYCLE_AVAILABLE = False
try:
    from CycleOrchestrator import cycle
    CYCLE_AVAILABLE = True
except ImportError:
    pass

# ---- Paths ----
HERMES_SESSIONS_DIR = Path.home() / ".hermes" / "sessions"
BRUTES_DIR = Path("/mnt/d/AEGIS_MEMORY/sessions_brutes")
BRUTES_DIR.mkdir(parents=True, exist_ok=True)
STATE_DIR = Path("/home/horta/AME_Project/session_states")
STATE_DIR.mkdir(parents=True, exist_ok=True)
VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")
ACTION_THRESHOLD = 10

# Critique Interne
CRITIQUE_AVAILABLE = False
NEG_VAULT_AVAILABLE = False
try:
    from N_CritiqueInterne import CritiqueInterne
    CRITIQUE_AVAILABLE = True
except ImportError:
    pass

try:
    from NegativeVault import NegativeVault
    NEG_VAULT = NegativeVault()
    NEG_VAULT_AVAILABLE = True
except ImportError:
    NEG_VAULT = None

# ---- Mots-clés SmartFilter ----
ATOM_KW = ["règle","regle","architecture","decision","correction","lecon",
    "bug","fix","config","design","workflow","méthode","methode",
    "api","securite","sécurité","conclusion","lesson","important",
    "créer","ajoute","comprendre","analyse","personnalite",
    "preference","plan","objectif","pipeline","dna","atome","vault",
    "ameliorer","evolution","refactor","structure","pattern",
    "strategy","algorithme","protocole","session","mémoire","memory"]

TRASH_KW = ["heartbeat","pong","ping","test test","blabla","trace",
    "debug","temp","temporaire","buffer","cache","listing"]


# ====================================================================
# SessionManager — compteur auto sessions/etapes/saves
# ====================================================================
class SessionManager:
    """Gère la références S{session}e{etape}s{sauvegarde}."""
    def __init__(self):
        self.session_id = 1
        self.etape = 1
        self.sauvegarde = 0  # 0 → premier _compress() donne s1
        self.action_count = 0
        self.last_save_ts = 0.0
        self.current_objective = ""
        self.current_step = ""
        self.metadata = {}  # {session_id: {"objective": ..., "steps": {etape: name}}}
        self._load()

    def _state_path(self): return STATE_DIR / "session_manager.json"
    def _load(self):
        sf = self._state_path()
        if sf.exists():
            try:
                with open(sf) as f: s = json.load(f)
                self.session_id = s.get("session_id", 1)
                self.etape = s.get("etape", 1)
                self.sauvegarde = s.get("sauvegarde", 0)  # 0 = pas encore de save
                self.action_count = s.get("action_count", 0)
                self.last_save_ts = s.get("last_save_ts", 0.0)
                self.current_objective = s.get("current_objective", "")
                self.current_step = s.get("current_step", "")
                self.metadata = s.get("metadata", {})
            except: pass
        AUTO_SAVE_WINDOW = 600  # 10 min max entre saves
        elapsed = time.time() - self.last_save_ts
        if elapsed > AUTO_SAVE_WINDOW and self.action_count >= 5:
            # Force save direct — pas juste un flag
            print(f"[COMPRES] AUTO-SAVE TRIGGER: {int(elapsed)}s depuis dernier save, {self.action_count} actions en attente")
            # On retourne un signal que CompresEngine va consommer
            self._auto_save_triggered = True
        else:
            self._auto_save_triggered = False

    def _save(self):
        import time as _t
        sf = self._state_path()
        sf.parent.mkdir(parents=True, exist_ok=True)
        with open(sf, "w") as f:
            json.dump({"session_id": self.session_id, "etape": self.etape,
                "sauvegarde": self.sauvegarde, "action_count": self.action_count,
                "last_save_ts": _t.time(),
                "current_objective": self.current_objective,
                "current_step": self.current_step, "metadata": self.metadata},
                f, indent=2)

    def new_session(self, objective: str):
        """Nouvel objectif → S+1, etape=1, save=1, count=0."""
        old_sid = self.session_id
        # Archiver l'ancienne session
        if old_sid > 0 and self.current_objective:
            self._archive_session(old_sid)
        self.session_id += 1
        self.etape = 1
        self.sauvegarde = 0  # 0 → premier _compress donne s1
        self.action_count = 0
        self.current_objective = objective
        self.current_step = ""
        self.metadata[str(self.session_id)] = {
            "objective": objective,
            "steps": {},
            "started": datetime.now().isoformat(),
        }
        self._log(f"SESSION", f"Nouvelle session S{self.session_id}: {objective}")
        self._save()

    def new_step(self, step_name: str):
        """Nouvelle phase → etape+1, save=0."""
        self.etape += 1
        self.sauvegarde = 0  # 0 → prochain _compress() donne s1
        self.current_step = step_name
        sid = str(self.session_id)
        if sid in self.metadata:
            if "steps" not in self.metadata[sid]:
                self.metadata[sid]["steps"] = {}
            self.metadata[sid]["steps"][str(self.etape)] = step_name
        self._log(f"ETAPE", f"Nouvelle étape S{self.session_id}e{self.etape}: {step_name}")
        self._save()

        # Injection contexte à chaque nouvelle étape aussi
        if CYCLE_AVAILABLE:
            ctx = cycle.get_injection_context(step_name, max_atoms=3)
            if ctx:
                self._buffer.append({
                    "type": "context:injected",
                    "content": ctx[:2000],
                    "ts": datetime.now().isoformat()
                })
                print(f"[CYCLE] contexte étape injecté ({len(ctx)} chars)")

    def increment_action(self) -> bool:
        """+1 action. Retourne True si threshold atteint.
        NOTE: n'incrémente PAS sauvegarde — _compress() le fait."""
        self.action_count += 1
        self._save()
        if self.action_count >= ACTION_THRESHOLD:
            self.action_count = 0
            self._save()
            return True
        return False

    def get_ref(self) -> str:
        return f"S{self.session_id}e{self.etape}s{self.sauvegarde}"

    def get_status(self) -> dict:
        return {
            "ref": self.get_ref(),
            "session": self.session_id,
            "etape": self.etape,
            "sauvegarde": self.sauvegarde,
            "action_count": self.action_count,
            "threshold": ACTION_THRESHOLD,
            "objective": self.current_objective,
            "step": self.current_step,
        }

    def _archive_session(self, sid: int):
        """Sauvegarde le résumé de session dans metadata."""
        sid_str = str(sid)
        if sid_str in self.metadata:
            self.metadata[sid_str]["ended"] = datetime.now().isoformat()
            self.metadata[sid_str]["total_saves"] = self.sauvegarde

    def _log(self, action_type: str, content: str):
        date = datetime.now().strftime("%Y%m%d")
        log_path = BRUTES_DIR / f"raw_actions_{date}.jsonl"
        entry = {
            "timestamp": datetime.now().isoformat(),
            "action": f"session:{action_type}",
            "content": content[:800],
            "ref": self.get_ref(),
        }
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ====================================================================
# SmartFilter intégré
# ====================================================================
class SmartFilter:
    @staticmethod
    def classify(content: str) -> dict:
        lower = content.lower()
        atom_score = sum(1 for kw in ATOM_KW if kw in lower)
        trash_score = sum(1 for kw in TRASH_KW if kw in lower)
        return {
            "durable": atom_score > trash_score and atom_score >= 1,
            "atom_keywords": [kw for kw in ATOM_KW if kw in lower][:5],
            "trash_signals": [kw for kw in TRASH_KW if kw in lower][:3],
            "score": atom_score - trash_score,
        }
    @staticmethod
    def build_proposal(content: str, source: str, ref: str) -> Optional[dict]:
        cls = SmartFilter.classify(content)
        if not cls["durable"]:
            return None
        return {
            "proposal_id": str(uuid.uuid4()),
            "content": content[:2000],
            "source": source,
            "ref_session": ref,
            "confidence": min(max(cls["score"] / 5, 0.1), 1.0),
            "keywords": cls["atom_keywords"],
            "timestamp": datetime.now().isoformat(),
            "parent_candidate": None,
            "reason": f"atome: {', '.join(cls['atom_keywords'][:3])}",
        }


# ====================================================================
# CompresEngine — le moteur principal
# ====================================================================
class CompresEngine:
    """Moteur de compression automatique avec session management."""
    def __init__(self):
        self.session = SessionManager()
        self._buffer = []       # tous les événements depuis dernière compression
        self._critique = CritiqueInterne() if CRITIQUE_AVAILABLE else None
        # AUTO-TRIGGER: si 10min+ sans save + actions en attente, on sauve DIRECT
        if getattr(self.session, '_auto_save_triggered', False):
            print("[COMPRES] Lance auto-save maintenant...")
            self._compress()

    # ---- API automatique (l'agent appelle ça) ----

    def new_session(self, objective: str):
        """Nouvel objectif → nouvelle session. Appeler au début d'une mission."""
        self._flush_buffer()
        self.session.new_session(objective)

    def new_step(self, step_name: str):
        """Nouvelle phase. Appeler à chaque changement d'étape."""
        self._flush_buffer()
        self.session.new_step(step_name)

    # Types de contenu qui déclenchent une sauvegarde immédiate
    AUTO_SAVE_TYPES = {"plan", "analyse", "architecture", "decision", "conclusion", "summary"}

    def log_plan(self, plan_text: str):
        """LOGUER un plan. SAVE immédiat (info dense)."""
        if not plan_text or len(plan_text.strip()) < 10: return
        self._add_event("plan", plan_text[:3000])
        self._log_raw("plan", plan_text[:500])
        self._compress()  # trigger immédiat — un plan est important

    def log_tool(self, tool_name: str, output: str = ""):
        """LOGUER un appel d'outil. SAVE toutes les 10 actions."""
        self._add_event("tool", f"[{tool_name}] {(output or '')[:2000]}")
        self._log_raw(f"tool:{tool_name}", (output or "")[:400])
        if self.session.increment_action():
            self._compress()

    def log_text(self, text: str, category: str = "decision"):
        """LOGUER du texte/décision.
        SAVE immédiat si catégorie importante (analyse/architecture/décision).
        Sinon, stocke dans buffer pour prochaine sauvegarde."""
        if not text or len(text.strip()) < 10: return
        etype = f"text:{category}"
        self._add_event(etype, text[:3000])
        self._log_raw(etype, text[:500])
        if category in ("analyse", "architecture", "decision", "conclusion"):
            self._compress()  # sauvegarde immédiate

    def log_summary(self, text: str):
        """LOGUER un résumé. SAVE immédiat (fin d'étape)."""
        if not text or len(text.strip()) < 10: return
        self._add_event("summary", text[:3000])
        self._log_raw("summary", text[:500])
        self._compress()  # fin d'étape = point de sauvegarde

    def log_finding(self, title: str, content: str, category: str = "analyse"):
        """LOGUER une trouvaille/découverte → atome vault direct.

        Usage: compres.log_finding("Niche YouTube", "6 niches identifiées: 1) ...")
        Crée un atome vault propre avec le contenu exact, pas de boilerplate.
        Déclenche save + vault immédiat.
        """
        if not content or len(content.strip()) < 10: return
        full_content = f"[{title}] {content}"
        self._add_event(f"finding:{category}", full_content[:3000])
        self._log_raw(f"finding:{category}", full_content[:500])
        self._compress()  # trigger immédiat

    # ---- Interne ----

    def _add_event(self, etype: str, content: str):
        self._buffer.append({
            "type": etype, "content": content,
            "ts": datetime.now().isoformat()
        })

    def _log_raw(self, action_type: str, content: str):
        date = datetime.now().strftime("%Y%m%d")
        log_path = BRUTES_DIR / f"raw_actions_{date}.jsonl"
        entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action_type,
            "content": content[:800],
            "ref": self.session.get_ref(),
            "session": {
                "id": self.session.session_id,
                "etape": self.session.etape,
                "save": self.session.sauvegarde,
                "count": self.session.action_count,
            }
        }
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _compress(self):
        """Compression réelle → fichier + vault. Incrémente save à chaque appel."""
        self.session.sauvegarde += 1  # chaque compression = nouveau save
        ref = self.session.get_ref()
        ts = datetime.now().isoformat()

        # 1. Construire le résumé structuré
        summary = self._build_summary(ref, ts)

        # 2. Sauvegarder le fichier compressé
        txt_path = BRUTES_DIR / f"{ref}.txt"
        txt_path.write_text(summary, encoding="utf-8")

        meta = {
            "ref": ref, "created": ts, "char_count": len(summary),
            "session": self.session.get_status(),
            "buffer_events": len(self._buffer),
            "objective": self.session.current_objective,
            "step": self.session.current_step,
        }
        meta_path = BRUTES_DIR / f"{ref}.json"
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        # 3. Extraire le contenu significatif du buffer pour le vault
        #    (au lieu du boilerplate === S64e2sXX ===)
        vault_content = self._extract_vault_content(summary, ref)

        # 4. Pipeline SmartFilter → Critique → Vault
        vault_result = self._feed_vault(ref, vault_content)

        # 4. CycleOrchestrator — cycle organique post-sauvegarde
        if CYCLE_AVAILABLE:
            cls = SmartFilter.classify(summary)
            keywords = cls.get("atom_keywords", [])
            cycle_result = cycle.on_save(ref, summary, keywords)
            if cycle_result.get("negative"):
                n = cycle_result["negative"]
                print(f"[CYCLE] négatif {n['action']}: {n.get('domaine','?')} "
                      f"score={n.get('new_score', n.get('priority_score','?'))}")
            if cycle_result.get("compact"):
                print(f"[CYCLE] compact: {cycle_result['compact']}")

        # 5. Persister session state (sauvegarde/compteurs survivent au crash)
        self.session._save()

        # 6. Vider buffer (garder contexte)
        self._buffer = self._buffer[-5:]

        print(f"[COMPRES] {ref} — {len(summary)} chars — vault={'OK' if vault_result.get('accepted') else 'REJET'}")

    def _build_summary(self, ref: str, ts: str) -> str:
        sid = self.session.session_id
        etape = self.session.etape
        sv = self.session.sauvegarde
        obj = self.session.current_objective or "(aucun)"
        step = self.session.current_step or "(aucune)"

        lines = []
        lines.append(f"=== {ref} | {ts} ===")
        lines.append(f"Objectif: {obj}")
        lines.append(f"Étape: {step}")
        lines.append(f"Événements: {len(self._buffer)}")

        # Grouper par type
        for etype in ["finding", "plan", "summary", "text:decision", "text:architecture",
                       "text:analyse", "text:", "tool"]:
            events = [e for e in self._buffer if e["type"].startswith(etype)]
            if not events: continue
            label = "TROUVAILLES" if etype == "finding" else \
                    "PLANS" if etype == "plan" else \
                    "RÉSUMÉS" if etype == "summary" else \
                    "DÉCISIONS" if "decision" in etype else \
                    "ARCHITECTURE" if "architecture" in etype else \
                    "ANALYSES" if "analyse" in etype else \
                    "TEXTES" if etype == "text:" else \
                    "OUTILS"
            lines.append(f"\n[{label}] ({len(events)})")
            for e in events[-8:]:
                txt = e["content"][:400]
                lines.append(f"  {txt[:1].upper()}{txt[1:]}" if txt else "")
                if len(e["content"]) > 400:
                    lines.append("  [truncated]")

        # Filtre
        cls = SmartFilter.classify("\n".join(lines))
        lines.append(f"\n[FILTRE] durable={cls['durable']} score={cls['score']}")
        if cls["atom_keywords"]:
            lines.append(f"  mots: {', '.join(cls['atom_keywords'])}")

        raw = "\n".join(lines)
        max_chars = 12000
        return raw[:max_chars] + "\n...[TR]" if len(raw) > max_chars else raw

    @staticmethod
    def _extract_vault_content(summary: str, ref: str) -> str:
        """Extrait le contenu significatif du buffer pour le vault.

        Priorité:
        1. Sections TROUVAILLES → contenu des findings
        2. Sections DÉCISIONS/ANALYSES → contenu décisionnel
        3. Fallback: tout le summary (pour les sessions sans findings explicites)

        Évite de créer des atomes avec juste le boilerplate === S64e2sXX ===
        """
        findings = []
        in_findings = False
        for line in summary.split('\n'):
            if line.startswith('[TROUVAILLES]'):
                in_findings = True
                continue
            elif line.startswith('['):
                in_findings = False
            elif in_findings and line.strip():
                findings.append(line.strip())

        if findings:
            # Plusieurs findings → les concaténer proprement
            return '\n'.join(findings)

        # Pas de findings → chercher décisions/analyses
        decisions = []
        in_decisions = False
        for line in summary.split('\n'):
            if line.startswith('[DÉCISIONS]') or line.startswith('[ANALYSES]'):
                in_decisions = True
                continue
            elif line.startswith('['):
                in_decisions = False
            elif in_decisions and line.strip():
                decisions.append(line.strip())

        if decisions:
            return '\n'.join(decisions)

        # Fallback: le summary complet (conserve le comportement d'origine)
        # Mais on enlève les 3 premières lignes de boilerplate si le reste est vide
        lines = [l for l in summary.split('\n')
                 if not l.startswith('===') and not l.startswith('Objectif:')
                 and not l.startswith('Étape:') and not l.startswith('Événements:')
                 and not l.startswith('[FILTRE]') and not l.startswith('...[TR]')]
        clean = '\n'.join(l for l in lines if l.strip())
        if clean.strip():
            return clean
        # Fallback: complètement vide → renvoyer qqchose qui sera rejecté par SmartFilter
        return ""

    def _feed_vault(self, ref: str, summary: str) -> dict:
        cls = SmartFilter.classify(summary)
        if not cls["durable"]:
            return {"accepted": False, "reason": "smartfilter: transitoire"}

        proposal = SmartFilter.build_proposal(summary, "Compres", ref)
        if not proposal:
            return {"accepted": False, "reason": "proposition vide"}

        # CritiqueInterne
        if self._critique:
            existing = []
            if VAULT_PATH.exists():
                try:
                    with open(VAULT_PATH) as f:
                        vdata = json.load(f)
                    vault_atoms = vdata.get("_vault", vdata)
                    existing = list(vault_atoms.values())
                except: pass
            crit = self._critique.evaluate(proposal["content"], existing_atoms=existing)
            if not crit["accepted"]:
                self._save_rejet(ref, proposal, crit)
                return {"accepted": False, "reason": f"critique: {crit['message']}",
                        "score": crit["score"]}

        # VaultArborescent + CycleOrchestrator pré-insertion
        try:
            from VaultArborescent import VaultArborescent
            vault = VaultArborescent(str(VAULT_PATH))
            parent = self._find_parent(vault, summary, cls["atom_keywords"])
            if parent: proposal["parent_candidate"] = parent

            # Pré-insertion: check similarité sémantique
            if CYCLE_AVAILABLE:
                sim_check = cycle.check_similarity(
                    proposal["content"], cls.get("atom_keywords")
                )
                if sim_check["action"] == "reject":
                    self._save_rejet(ref, proposal, {"message": f"orchestrator: {sim_check['reason']}", "score": 0})
                    return {"accepted": False, "reason": sim_check["reason"]}
                elif sim_check["action"] == "link_child":
                    # Forcer le parent_candidate
                    proposal["parent_candidate"] = sim_check["target_atom_id"]
                elif sim_check["action"] == "suggest_parent":
                    if not proposal.get("parent_candidate"):
                        proposal["parent_candidate"] = sim_check["target_atom_id"]

            vresult = vault.validate_proposal(proposal)
            if vresult["accepted"]:
                vault.save()
                self._save_accepted(ref, proposal, vresult)
            return vresult
        except Exception as e:
            return {"accepted": False, "reason": f"erreur: {e}"}

    def _find_parent(self, vault, summary: str, keywords: list) -> Optional[str]:
        if not keywords: return None
        kw_set = set(keywords)
        for rid in list(vault.roots)[:20]:
            atom = vault.vault.get(rid, {})
            atom_tags = set(t.lower() for t in atom.get("tags", []))
            if atom_tags & kw_set: return rid
        return None

    def _save_accepted(self, ref, proposal, vresult):
        d = Path("/home/horta/AME_Project/version_sandbox/smartfilter/proposals")
        d.mkdir(parents=True, exist_ok=True)
        (d / f"accepted_{ref}.json").write_text(
            json.dumps({"proposal": proposal, "vault_result": vresult}, indent=2,
                       ensure_ascii=False), encoding="utf-8")
    def _save_rejet(self, ref, proposal, crit):
        d = Path("/home/horta/AME_Project/version_sandbox/smartfilter/rejet")
        d.mkdir(parents=True, exist_ok=True)
        (d / f"rejet_{ref}.json").write_text(
            json.dumps({"ref": ref, "proposal_id": proposal["proposal_id"],
                "reason": crit["message"], "score": crit["score"],
                "timestamp": datetime.now().isoformat()}, indent=2,
                       ensure_ascii=False), encoding="utf-8")

    def _flush_buffer(self):
        """Force flush à chaque changement de session/etape."""
        if self._buffer:
            self._compress()

    # ---- Recherche ----

    def search(self, query: str, limit: int = 5) -> List[dict]:
        """Cherche dans les sessions compressées par contenu.
        Usage: compres.search("module X") → sessions pertinentes."""
        query_lower = query.lower()
        results = []

        # Chercher dans les .txt
        for f in sorted(BRUTES_DIR.glob("*.txt")):
            try:
                content = f.read_text(encoding="utf-8")
                if query_lower in content.lower():
                    # Extraire les infos clés
                    lines = content.split("\n")
                    obj = ""
                    step = ""
                    for line in lines:
                        if line.startswith("Objectif:"): obj = line[10:].strip()
                        if line.startswith("Étape:"): step = line[7:].strip()
                    results.append({
                        "ref": f.stem,
                        "file": str(f),
                        "objective": obj,
                        "step": step,
                        "size": len(content),
                        "preview": "\n".join(lines[:5]),
                    })
            except: pass

        # Chercher dans les metadata de session
        for sid, meta in self.session.metadata.items():
            obj = meta.get("objective", "")
            if query_lower in obj.lower():
                results.append({
                    "session": sid,
                    "objective": obj,
                    "type": "session_meta",
                    "steps": list(meta.get("steps", {}).values()),
                })

        results.sort(key=lambda r: r.get("size", 0), reverse=True)
        return results[:limit]

    def get_session_ref(self) -> str:
        return self.session.get_ref()

    def get_status(self) -> dict:
        return {
            "session": self.session.get_status(),
            "buffer_len": len(self._buffer),
            "critique": CRITIQUE_AVAILABLE,
            "vault": str(VAULT_PATH),
            "searchable_sessions": len(list(BRUTES_DIR.glob("*.txt"))),
        }


# ====================================================================
# Watcher Daemon — background auto-compression
# ====================================================================
def watch_daemon(interval: int = 30):
    """
    Daemon de fond. Surveille le JSONL et compresse automatiquement
    toutes les 10 nouvelles actions. Lancement: python3 Compres.py --watch
    """
    print(f"[COMPRES DAEMON] Démarrage (interval={interval}s)")
    engine = CompresEngine()
    last_count = 0

    while True:
        try:
            # Compter les lignes dans le JSONL du jour
            date = datetime.now().strftime("%Y%m%d")
            log_path = BRUTES_DIR / f"raw_actions_{date}.jsonl"
            current_count = 0
            if log_path.exists():
                current_count = sum(1 for _ in open(log_path))

            if current_count - last_count >= ACTION_THRESHOLD:
                print(f"[COMPRES DAEMON] {current_count - last_count} nouvelles actions → compression")
                engine._compress()
                last_count = current_count

        except Exception as e:
            print(f"[COMPRES DAEMON] Erreur: {e}")

        time.sleep(interval)


# ====================================================================
# Singleton + CLI
# ====================================================================
compres = CompresEngine()  # singleton — l'agent importe ça

if __name__ == "__main__":
    import sys
    if "--watch" in sys.argv:
        watch_daemon()
    else:
        print("=== Compres v3 — AUTO ===")
        print(json.dumps(compres.get_status(), indent=2, ensure_ascii=False))
        print(f"Usage: python3 Compres.py --watch (daemon)")
        print(f"Dans le code: from Compres import compres")
