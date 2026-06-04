# Autonomous Memory Engine (AME)

**A self-organizing, hierarchical memory system for LLM agents.**

AME is not a RAG. Not a vector database. Not a context window hack. It is a **living memory organism** with two brains, a six-state atomic lifecycle, and autonomous self-correction.

---

## Core Architecture

### Two Brains

**Positive Vault** (`VaultArborescent.py`)
Memory atoms that work — facts, preferences, patterns, skills. Each atom goes through a lifecycle:

```
draft → review → approved → active → stale → eclipsed
                                  ↑_________________|
                               (re-activation possible)
```

- SHA256 gatekeeper prevents corruption and duplicates
- Auto-decay after 14 days (stale) / 60 days (eclipsed)
- Atoms can be re-activated from any state

**Negative Vault** (`NegativeVault.py`)
Memory atoms that failed — errors, corrections, anti-patterns with embedded solutions. Never purged. Bi-directional scoring:

| Score | Effect |
|-------|--------|
| High **severity** + low **improvement** | Still needs attention — warning |
| High **improvement** | Lesson learned — becomes a positive atome |
| Correction repeats | Severity drops, improvement rises |

When `improvement_score ≥ 5`, the NegativeVault automatically bridges into the Positive Vault as a `LESSON` atom.

### Session Engine (`Compres.py`)

Tracks every session with `S{session}e{step}s{save}` notation. Auto-saves every 10 actions. Feeds directly into both vaults. No manual intervention needed.

### Organic Bridge (`CycleOrchestrator.py`)

Detects corrections mid-session. Pre-inserts new atoms via TF-IDF similarity. Runs periodic compaction every 10 saves. Bridges detected patterns between the two brains.

### VectorIndex (`VectorIndex.py`)

TF-IDF based similarity engine. Pre-insertion sanity checks:
- `reject` ≥ 0.65 similarity (duplicate prevention)
- `link` ≥ 0.40 similarity (related atom suggestion)
- `suggest` ≥ 0.20 similarity (weak reference)

### MentalSandbox

Simulates decisions by consulting **both** vaults before acting. Runs a mini-simulation of what to do based on what worked (positive) and what failed (negative).

---

## Why This Design

| Problem | AME Solution |
|---------|-------------|
| RAG forgets | Atoms never deleted, only eclipsed or linked |
| Context window limits | Auto-compression + importance decay |
| Repeating errors | Negative vault + auto-correction detection |
| Hard to debug memory | SHA256 audit + full state lifecycle |
| Vendor lock-in | Zero cloud, zero subscriptions, local-only |

---

## Getting Started

The code is here. Read it. Understand it. Build with it.

AME is a framework, not a plug-and-play product. The concepts are documented; the integration is yours to make.

---

## License

MIT
