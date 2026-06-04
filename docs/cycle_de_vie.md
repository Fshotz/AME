# AME Atom Lifecycle

Every atom in the vault goes through a living cycle.

## State Diagram

```
    ┌──────┐
    │ draft│ ← born from a session observation
    └──┬───┘
       │ reviewed by CritiqueInterne
       ▼
    ┌────────┐
    │ review │ ← quality gate (≥ 0.6 threshold)
    └──┬─────┘
       │ approved / rejected
       ▼
    ┌──────────┐
    │ approved │ ← queued for integration
    └──┬───────┘
       │ activated
       ▼
    ┌────────┐
    │ active │ ← fully operational in memory
    └──┬─────┘
       │ not referenced for 14 days
       ▼
    ┌───────┐
    │ stale │ ← eligible for re-activation or eclipse
    └──┬────┘
       │ inactive for 60 days
       ▼
    ┌──────────┐
    │ eclipsed │ ← archived (can still be resurrected)
    └──────────┘
```

## Transitions

| From | To | Trigger |
|------|----|---------|
| draft | review | Quality scoring complete |
| review | approved | Score ≥ 0.6 |
| review | draft | Score < 0.6 (revision needed) |
| approved | active | Activation signal |
| active | stale | No reference for 14 days |
| stale | active | Re-reference detected |
| stale | eclipsed | Inactive for 60 days |
| eclipsed | active | Resurrection event |

## Gatekeeper

Before any state change, the gatekeeper runs:

1. **SHA256 hash** of `content:tags:source`
2. **Duplicate lookup** against active atoms
3. **TF-IDF pre-check** for near-duplicates

If similar atom exists with cosinus ≥ 0.65, the new atom is rejected. Exact duplicate detection via existing hash rejects before TF-IDF runs.
