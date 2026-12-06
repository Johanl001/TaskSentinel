# Task Authoring Guide

Each TaskSentinel task is a self-contained directory:

```text
my-task/
├── task.yaml
├── problem.md
├── starter/
│   └── solution.py
├── reference/
│   └── solution.py
├── tests/
│   └── test_solution.py
└── adversarial/          # optional custom adversarial candidates
    └── hardcode_edge/
        └── solution.py
```

## `task.yaml` Schema

```yaml
id: my-task-slug
version: "1.0.0"
title: Human-Readable Task Title
description: Concise summary of the engineering task.
language: python
difficulty_declared: medium   # easy | medium | hard | expert
tags:
  - algorithms
author: Author Name
execution:
  test_command: ["pytest", "-q"]
  timeout_seconds: 30
  memory_limit_mb: 512
  cpu_limit: 1.0
  network_disabled: true
  python_version: "3.11"
  reproducibility_runs: 3
thresholds:
  min_mutation_score: 0.70
  min_coverage_percent: 80.0
  min_adversarial_detection_rate: 1.0
  require_starter_fail: true
  require_reference_pass: true
  require_reproducible: true
```

## Best Practices

1. **Keep tests decoupled from `reference/`**: Tests must import only the module names present in `starter/` and `reference/`.
2. **Ensure starter fails**: Starter code should expose the expected public signatures while failing public tests.
3. **Avoid trivial smoke tests**: Test boundary inputs, error handling, state transitions, and multiple distinct cases so hardcoded stubs cannot pass.
4. **Eliminate nondeterminism**: Do not rely on wall-clock sleeps, unseeded randomness, or unsorted iteration order in assertions.
