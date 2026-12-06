"""Requirement-to-test traceability analyzer."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from tasksentinel.models import RequirementTraceItem, TaskDefinition, TraceabilitySummary

_REQ_LINE_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\*{0,2}(REQ-\d{1,3})\*{0,2}[:\-\s]+(.+)$")
_REQ_ID_RE = re.compile(r"\bREQ-\d{1,3}\b")
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "must",
        "that",
        "this",
        "from",
        "into",
        "when",
        "after",
        "before",
        "should",
        "shall",
        "each",
        "have",
        "jobs",
        "job",
        "task",
        "queue",
    }
)


def _extract_requirements(task: TaskDefinition) -> list[tuple[str, str]]:
    """Extract requirement (id, description) pairs from manifest or problem.md."""
    reqs: list[tuple[str, str]] = []
    if task.manifest.requirements:
        for idx, raw in enumerate(task.manifest.requirements, start=1):
            match = _REQ_ID_RE.search(raw)
            req_id = match.group(0) if match else f"REQ-{idx:02d}"
            reqs.append((req_id, raw.strip()))
        return reqs

    seen: set[str] = set()
    for line in task.problem_statement.splitlines():
        m = _REQ_LINE_RE.match(line)
        if m:
            req_id, desc = m.group(1), m.group(2).strip()
            if req_id not in seen:
                seen.add(req_id)
                reqs.append((req_id, desc))
    return reqs


def _collect_test_metadata(task: TaskDefinition) -> list[tuple[str, str]]:
    """Collect `(test_node_label, searchable_text)` for each test function in `tests/`."""
    tests_dir = task.root_dir / task.manifest.paths.tests
    entries: list[tuple[str, str]] = []

    for rel in task.test_files:
        if not (Path(rel).name.startswith("test_") or Path(rel).name.endswith("_test.py")):
            continue
        file_path = tests_dir / rel
        if not file_path.is_file():
            continue
        try:
            source = file_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
        except (OSError, SyntaxError):
            continue

        lines = source.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test_"
            ):
                doc = ast.get_docstring(node) or ""
                start = max(0, node.lineno - 3)
                end = min(len(lines), getattr(node, "end_lineno", node.lineno) or node.lineno)
                snippet = "\n".join(lines[start:end])
                entries.append((f"{rel}::{node.name}", f"{node.name}\n{doc}\n{snippet}"))
    return entries


def _keywords(text: str) -> set[str]:
    tokens = {tok for tok in re.findall(r"[a-z0-9_]{4,}", text.lower()) if tok not in _STOPWORDS}
    return tokens


def analyze_traceability(task: TaskDefinition) -> TraceabilitySummary:
    """Map documented task requirements to discovered test functions."""
    requirements = _extract_requirements(task)
    if not requirements:
        return TraceabilitySummary()

    test_entries = _collect_test_metadata(task)
    items: list[RequirementTraceItem] = []

    for req_id, desc in requirements:
        explicit_matches = [label for label, blob in test_entries if req_id in blob]
        if explicit_matches:
            items.append(
                RequirementTraceItem(
                    requirement_id=req_id,
                    description=desc,
                    covered=True,
                    match_method="explicit_tag",
                    matched_tests=explicit_matches,
                )
            )
            continue

        req_kw = _keywords(desc)
        kw_matches: list[str] = []
        if req_kw:
            for label, blob in test_entries:
                overlap = req_kw & _keywords(blob.replace("_", " "))
                if len(overlap) >= min(2, len(req_kw)):
                    kw_matches.append(label)

        if kw_matches:
            items.append(
                RequirementTraceItem(
                    requirement_id=req_id,
                    description=desc,
                    covered=True,
                    match_method="keyword_match",
                    matched_tests=kw_matches,
                )
            )
        else:
            items.append(
                RequirementTraceItem(
                    requirement_id=req_id,
                    description=desc,
                    covered=False,
                    match_method="unmapped",
                    matched_tests=[],
                )
            )

    total = len(items)
    covered = sum(1 for i in items if i.covered)
    return TraceabilitySummary(
        total_requirements=total,
        covered_requirements=covered,
        uncovered_requirements=total - covered,
        coverage_ratio=round(covered / total, 4) if total > 0 else None,
        items=items,
    )
