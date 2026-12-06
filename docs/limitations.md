# Limitations

TaskSentinel is designed to surface common coding-benchmark failures objectively, not to claim mathematical proof of task quality.

1. **Automated QA Does Not Prove Semantic Completeness**: High mutation scores and adversarial rejection do not guarantee that tests cover every requirement stated in `problem.md`.
2. **Heuristic Composite Index**: `heuristic_composite_index` is an informational summary weighted across automated checks. It must never be cited as proof of benchmark validity or security.
3. **Local Mode Isolation**: On Windows or environments without a running Docker daemon, `LocalSubprocessExecutor` provides directory and `PYTHONPATH` isolation but not OS-level sandboxing.
4. **Mutation Budget & Equivalent Mutants**: AST mutation caps evaluation at `max_mutants` (default 40) to keep runtime bounded, and some surviving mutants may be semantically equivalent to the original code.
5. **Coverage Scope**: Coverage JSON collection currently runs in `local` mode for `pytest`-based tasks.
6. **Difficulty Calibration Sample Size**: Empirical difficulty tiers require at least 3 attempts from a real (non-mock) AI agent provider; small sample sizes still carry statistical variance.
7. **Language Scope**: Current AST analyzers and mutators target Python tasks (`language: python`).
