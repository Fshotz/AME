# Bi-Directional Negative Scoring

The Negative vault uses two competing scores to determine whether an error still needs attention or has become a lesson learned.

## Severity

How bad is this problem **right now**?

```
severity = INITIAL_SEVERITY - (correction_count × DECAY_SEVERITY_PER_FIX)
```

- Starts at `1.0` for every new error.
- Drops by `0.05` each time the system handles the error correctly.
- Higher severity → higher attention priority.

## Improvement Score

How much has the system **learned** from this problem?

```
improvement = correction_count × IMPROVEMENT_PER_FIX
```

- Starts at `0.0`.
- Increases by `0.2` each successful correction.
- Higher improvement → higher lesson value.

## Dual Reading

### attention_priority()
List atoms sorted by **(severity × ATTENTION_WEIGHT) - (improvement × LESSON_WEIGHT)**

This means:
- A problem with severity 1.0 and improvement 0.0 → high attention needed.
- A problem with severity 0.2 and improvement 8.0 → low attention, already learned.

### lesson_value()
List atoms sorted by **improvement_score**

This means:
- Errors that have been corrected many times become institutional knowledge.
- When improvement ≥ 5, the atom bridges to the Positive Vault as a `LESSON`.

## Perspective

| Score | Positive Vault | Negative Vault |
|-------|---------------|----------------|
| High severity | — | Still dangerous, monitor |
| High improvement | Creates a LESSON atom | Archived (but not deleted) |
| Both high | — | Handle as critical, extract lesson |
| Both low | Stale / eclipsed | Eclipsed (never deleted) |

## Never Purged

Negative atoms are **never deleted**. Even at improvement 100+ and severity 0, they persist as historical record. This prevents the system from making the same mistake twice after a full system reset.
