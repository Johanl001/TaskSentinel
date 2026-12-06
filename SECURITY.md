# Security Policy

## Reporting a Vulnerability

Please do not open public GitHub issues for suspected security vulnerabilities in TaskSentinel.
Instead, report security issues privately to the maintainer (`dmd007321@gmail.com`) with:

- A clear description of the vulnerability and affected component.
- Steps or a minimal proof of concept to reproduce the issue.
- Potential impact on untrusted task execution or host isolation.

## Threat Model Notice

TaskSentinel executes code from third-party task repositories. Use `--mode docker`
for untrusted task code so executions run with `--network none`, `--read-only`,
dropped privileges, and CPU/memory/PID bounds. Local subprocess execution is
intended only for trusted tasks during development.
