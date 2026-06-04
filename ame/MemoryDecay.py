#!/usr/bin/env python3
"""
MemoryDecay.py — Degradation automatique des atomes + purge.
"""
import json
from datetime import datetime
from pathlib import Path

VAULT_PATH = Path("/home/horta/AME_Project/aegis_vault_v7.json")
TRASH_DIR = Path("/mnt/d/AEGIS_MEMORY/corbeille")
TRASH_DIR.mkdir(parents=True, exist_ok=True)
DECAY_RATE = 0.02
CRIT_MULT = 0.5
THRESH = 0.3
STATE = Path("/home/horta/AME_Project/session_states/decay_cycle.json")

class MemDecay:
    def __init__(self):
        self.cycle = self._lc()
    def _lc(self):
        if STATE.exists():
            with open(STATE,'r') as f:
                data = json.load(f)
            if isinstance(data, dict) and "cycle_count" not in data:
                data = {"cycle_count":0,"last_run":None,"purged_total":0}
            return data
        return {"cycle_count":0,"last_run":None,"purged_total":0}
    def _sc(self):
        with open(STATE,'w') as f: json.dump(self.cycle,f,indent=2)
    def run_cycle(self):
        if not VAULT_PATH.exists(): return {"stat":"empty"}
        with open(VAULT_PATH,'r') as f: raw=json.load(f)
        # Support v7 format: {"_vault": {uuid: atom, ...}} or flat {uuid: atom}
        vault = raw.get("_vault", raw) if isinstance(raw, dict) else raw
        if not vault: return {"stat":"empty"}
        bc = len(vault); deg=[]; pur=[]
        for uid,ad in list(vault.items()):
            co = ad.get("confidence",0.5)
            tags = ad.get("tags",[])
            ir = "critique" in tags or co > 0.8
            er = DECAY_RATE * CRIT_MULT if ir else DECAY_RATE
            nc = max(0.0, co - er)
            ad["confidence"] = round(nc,4)
            ad["decay_ts"] = datetime.now().isoformat()
            deg.append({"uid":uid,"o":co,"n":nc})
            if nc < THRESH:
                pur.append(uid)
                self._purge(uid,ad)
        for u in pur: vault.pop(u,None)
        if isinstance(raw, dict) and "_vault" in raw:
            raw["_vault"] = vault
            with open(VAULT_PATH,'w') as f: json.dump(raw,f,indent=2,ensure_ascii=False)
        else:
            with open(VAULT_PATH,'w') as f: json.dump(vault,f,indent=2,ensure_ascii=False)
        self.cycle["cycle_count"]+=1; self.cycle["last_run"]=datetime.now().isoformat()
        self.cycle["purged_total"]=self.cycle.get("purged_total",0)+len(pur)
        self._sc()
        return {"stat":"ok","cycle":self.cycle["cycle_count"],"before":bc,"after":len(vault),"degraded":len(deg),"purged":len(pur),"decay_rate":DECAY_RATE}
    def _purge(self,uid,ad):
        tf=TRASH_DIR/f"{uid[:8]}_{datetime.now().strftime('%Y%m%d%H%M%S')}.json"
        with open(tf,'w') as f: json.dump({"uid":uid,"at":datetime.now().isoformat(),"reason":"decay","data":ad},f,indent=2,ensure_ascii=False)
    def stats(self):
        s=dict(self.cycle)
        if VAULT_PATH.exists():
            with open(VAULT_PATH,'r') as f:
                raw=json.load(f)
            v = raw.get("_vault", raw) if isinstance(raw, dict) else raw
            if isinstance(v, dict):
                s["atoms"]=len(v)
                cs=[a.get("confidence",0) for a in v.values()]
                if cs: s["avg"]=round(sum(cs)/len(cs),3); s["min"]=round(min(cs),3); s["below"]=sum(1 for c in cs if c<THRESH)
        return s
    def boost(self,uid,amt=0.2):
        if not VAULT_PATH.exists(): return False
        with open(VAULT_PATH,'r') as f: raw=json.load(f)
        v = raw.get("_vault", raw) if isinstance(raw, dict) else raw
        if not isinstance(v, dict): return False
        if uid in v:
            v[uid]["confidence"]=min(1.0,v[uid].get("confidence",0.5)+amt)
            if isinstance(raw, dict) and "_vault" in raw:
                raw["_vault"] = v
                with open(VAULT_PATH,'w') as f: json.dump(raw,f,indent=2,ensure_ascii=False)
            else:
                with open(VAULT_PATH,'w') as f: json.dump(v,f,indent=2,ensure_ascii=False)
            return True
        return False
    def run_dreaming(self) -> dict:
        """Dreaming Mode 3-stage: ANALYSE -> CONSOLIDE -> SANTE."""
        if not VAULT_PATH.exists():
            return {"status": "error", "reason": "no vault"}
        with open(VAULT_PATH,'r') as f: raw=json.load(f)
        vault = raw.get("_vault", raw) if isinstance(raw, dict) else raw
        atoms = list(vault.values())
        if not atoms:
            return {"status": "error", "reason": "empty vault"}
        report = {"timestamp": datetime.now().isoformat(), "atoms_before": len(atoms)}
        # STAGE 1: ANALYSE — redondances + tags
        redundant = []; tags_usage = {}
        for uid, ad in vault.items():
            for t in ad.get("tags", []): tags_usage[t] = tags_usage.get(t, 0) + 1
        atom_items = list(vault.items())
        for i in range(len(atom_items)):
            for j in range(i+1, len(atom_items)):
                uid_i, ad_i = atom_items[i]; uid_j, ad_j = atom_items[j]
                ci = ad_i.get("content","").lower()[:200]; cj = ad_j.get("content","").lower()[:200]
                if not ci or not cj: continue
                from difflib import SequenceMatcher
                sim = SequenceMatcher(None, ci, cj).ratio()
                if sim >= 0.75: redundant.append((uid_i[:8], uid_j[:8], round(sim,3)))
        report["redundant_pairs"] = len(redundant)
        report["top_tags"] = dict(sorted(tags_usage.items(), key=lambda x:-x[1])[:5])
        # STAGE 2: CONSOLIDE — suggestions parent/enfant
        orphan_roots = [uid[:8] for uid, ad in vault.items() if not ad.get("parent_id") and not ad.get("children")]
        suggestions = []
        for uid_a, uid_b, sim in redundant[:3]:
            suggestions.append({"type":"merge","atoms":[uid_a,uid_b],"sim":sim})
        tag_groups = {}
        for uid, ad in vault.items():
            key = tuple(sorted(ad.get("tags",[])))
            if key: tag_groups.setdefault(key,[]).append(uid[:8])
        for tk, mems in tag_groups.items():
            if len(mems) >= 3:
                suggestions.append({"type":"cluster","tag":list(tk),"count":len(mems)})
        report["suggestions"] = suggestions[:5]; report["orphan_roots"] = len(orphan_roots)
        # STAGE 3: SANTE — health scoring
        ages = []; confs = []
        for ad in vault.values():
            ts = ad.get("timestamp","")
            if ts:
                try: ages.append((datetime.now() - datetime.fromisoformat(ts)).total_seconds()/86400)
                except: pass
            confs.append(ad.get("confidence",0.5))
        freshness = 100 - min(100, (sum(ages)/len(ages))*10 if ages else 0)
        integrity = (sum(1 for c in confs if c>=0.5)/len(confs))*100 if confs else 100
        decay_risk = (sum(1 for c in confs if c<THRESH)/len(confs))*100 if confs else 0
        health = round(0.25*freshness + 0.30*integrity + 0.15*min(100,len(tags_usage)*10) + 0.30*(100-decay_risk), 1)
        report["health"] = {"score":health,"freshness":round(freshness,1),"integrity":round(integrity,1),"decay_risk":round(decay_risk,1)}
        report["needs_attention"] = health < 70 or len(redundant) > 3
        return report
if __name__=="__main__":
    import sys
    md=MemDecay()
    if "--dream" in sys.argv: print(json.dumps(md.run_dreaming(),indent=2,ensure_ascii=False))
    else: print(json.dumps(md.run_cycle(),indent=2,ensure_ascii=False))
