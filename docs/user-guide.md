# User Guide

## Discovering Tasks

```powershell
uv run tasksentinel list examples
```

## Validating a Task

```powershell
uv run tasksentinel validate examples/python-async-job-queue
```

## Evaluating a Single Task

Run full QA, adversarial checks, AST mutation testing, coverage, and reproducibility checks:

```powershell
uv run tasksentinel evaluate examples/python-async-job-queue --formats json,md,html
```

Useful options:

- `--mode docker`: Execute task commands inside isolated Docker containers.
- `--runs 5`: Override number of clean reproducibility runs.
- `--max-mutants 40`: Cap the number of AST mutants evaluated.
- `--no-mutation`: Skip mutation testing for fast iteration.
- `--agent-provider mock --agent-attempts 3`: Run optional agent evaluation using the deterministic offline mock provider.
- `--strict-exit`: Exit `0` for `PASS`, `2` for `NEEDS_REVISION`, `1` for `REJECT`.

## Sweeping a Benchmark Directory

```powershell
uv run tasksentinel sweep examples
```

## Inspecting Persisted Runs

```powershell
uv run tasksentinel history
uv run tasksentinel show <report_id>
```
