# ADR 003: Cross-Platform AST Mutation & Adversarial Candidates

## Context
`mutmut` relies on POSIX-only primitives (`fork`, `resource`) and does not run natively on Windows. Furthermore, mutation testing alone misses structural gaming such as hardcoded constant returns when tests only check trivial inputs.

## Decision
- Implement a signature-preserving adversarial candidate generator (`no_op`, `hardcoded`, `inverted`, `boundary`) plus custom candidate directory loading.
- Implement `BuiltinASTMutator` using Python's standard `ast` module and isolated `TaskExecutor` runs so mutation testing works identically across Windows, macOS, Linux, and Docker, while retaining an optional `mutmut` CLI adapter on POSIX.
