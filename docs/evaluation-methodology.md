# Evaluation Methodology

TaskSentinel evaluates coding tasks across seven stages rather than trusting a single reference test pass.

## 1. Structural & Metadata Validation
Verifies `task.yaml` schema, non-empty `problem.md`, valid Python AST syntax in `starter/`, `reference/`, and `tests/`, presence of `test_*` functions, and ensures tests do not import `reference` directly.

## 2. Starter Verification
Executes public tests against `starter/`. If starter code already passes all tests, TaskSentinel flags a `starter_anomaly` and issues `REJECT` (unless `require_starter_fail: false`).

## 3. Reference Verification & Coverage
Executes public tests against `reference/`. When pytest and local mode are active, collects real line and branch coverage via `coverage.py`.

## 4. Adversarial Candidate Evaluation
Synthesizes AST-transformed candidate implementations from `reference/` while preserving signatures:
- `no_op`: Replaces function/method bodies with `pass`.
- `hardcoded`: Replaces bodies with constant return values matching return type hints.
- `inverted`: Flips boolean literals and comparison operators.
- `boundary`: Perturbs `<`/`<=`, `>`/`>=`, and `+`/`-` operators.
- `custom`: Runs any author-supplied candidates under `adversarial/`.

If a `no_op` or `hardcoded` candidate passes all tests, the task is immediately marked **`REJECT`**.

## 5. Mutation Testing
Generates single-site AST mutants across `reference/` (`BinOp`, `Compare`, `BoolOp`, `BoolConst`, `ReturnNone`) and executes the test suite against each mutant with tight timeouts. Survivals expose untested branches or weak assertions. On Linux/Docker, `mutmut` can also be invoked when requested.

## 6. Reproducibility & Flakiness Detection
Stages `reference/` into `N` independent clean temporary workspaces and runs the test suite repeatedly. Mixed pass/fail outcomes, differing exit codes, or environment fingerprint changes mark `flaky_detected = true` and trigger `NEEDS_REVISION`.

## 7. Difficulty Calibration
Combines static code metrics (LOC, diff size, test count) with optional empirical agent solve rates. Empirical calibration requires at least 3 attempts from a non-mock AI agent provider; otherwise `calibration_status` is explicitly reported as `unverified`.

## Decision Rules

- **`REJECT`**: Structural errors, reference test failure, starter already passing, or any `no_op`/`hardcoded` candidate passing public tests.
- **`NEEDS_REVISION`**: Logic/boundary adversarial bypass, flaky behavior, mutation score below threshold, or line coverage below threshold.
- **`PASS`**: All automated checks meet configured thresholds. (`PASS` certifies automated QA criteria only; see [Limitations](limitations.md).)
