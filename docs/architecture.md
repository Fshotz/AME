# AME Architecture — Technical Overview

## Core Concept

AME eliminates "context loss" by maintaining two permanent, self-auditing memory structures that operate in parallel. One collects what works, the other collects what fails — and the two inform each other organically.

## Directory Layout (Reference)

```
AME_Project/
├── VaultArborescent.py       ← Positive vault + gatekeeper + lifecycle manager
├── VectorIndex.py            ← TF-IDF similarity engine + contradiction detection
├── Compres.py                ← Session engine + auto-save + vault pipeline
├── CycleOrchestrator.py      ← Organic bridge between sessions and vaults
├── NegativeVault.py          ← Dedicated negative brain
├── DreamConsolidator.py      ← Nightly merge and cluster optimization
├── ConfidenceFeedback.py     ← Learning feedback loop
├── MentalSandbox.py          ← Dual-brain simulation engine
├── N_CritiqueInterne.py      ← Quality gate (≥0.6 threshold)
├── SmartFilterV3.py          ← Session brute pre-filter
├── MemoryDecay.py            ← Three-stage dreaming decay
├── dual_brain_router.py      ← Routes queries to optimal model
├── auto_model.py             ← Unified LLM gateway (local + API)
├── evolution_adn.py          ← Personality and behavior DNA
├── aegis_vault_v7.json       ← Positive memory vault (example)
└── negatives_vault.json      ← Negative memory vault (example)
```

## Lifecycle

Every atom in the positive vault has a state:

- **draft**: New observation, not yet validated.
- **review**: Under quality check (CritiqueInterne ≥ 0.6).
- **approved**: Passed review, queued for activation.
- **active**: Fully integrated into system memory.
- **stale**: Not referenced in 14+ days; eligible for decay.
- **eclipsed**: Archived after 60 days of inactivity. Not deleted — can be resurrected.

Transitions are enforced by `VALID_TRANSITIONS` mapping and `STALE_AFTER_DAYS` / `ECLIPSE_AFTER_DAYS` constants.

## Negative Vault Scoring

Atoms in the negative vault carry two competing scores:

1. **severity** (initial 1.0): How bad the failure was. Decreases by `DECAY_SEVERITY_PER_FIX` (0.05) each time the error is correctly handled.
2. **improvement_score** (initial 0.0): How well the system has learned from this error. Increases by `IMPROVEMENT_PER_FIX` (0.2) each successful correction.

**Bridge to positive**: When `improvement_score ≥ MAX_LESSON_ECLIPSE` (default 5), the negative atom produces a `LESSON` atom in the positive vault — the failure has become institutional knowledge.

## Integrity

Every write to the positive vault is checksummed via SHA256. Duplicate detection runs before insertion. The gatekeeper maintains a hash registry.
