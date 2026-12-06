# ADR 001: Evaluation Decision Model (`PASS` / `NEEDS_REVISION` / `REJECT`)

## Context
A numeric score alone can obscure disqualifying flaws (e.g., high line coverage while a hardcoded constant passes tests, or a task whose starter implementation already passes).

## Decision
TaskSentinel outputs a discrete categorical decision (`PASS`, `NEEDS_REVISION`, `REJECT`) driven by explicit gating rules alongside an informational `heuristic_composite_index`:
- `REJECT` is triggered on structural failures, reference failures, starter-already-passing anomalies, or any `no_op`/`hardcoded` adversarial bypass.
- `NEEDS_REVISION` is triggered on logic/boundary adversarial bypasses, flaky execution, or mutation/coverage scores below configured thresholds.
- `heuristic_composite_index` is explicitly documented as non-authoritative.
