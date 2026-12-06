"""Synthetic and custom adversarial candidate generators."""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from tasksentinel.models import TaskDefinition

CandidateCategory = Literal["no_op", "hardcoded", "inverted", "boundary", "custom"]


@dataclass
class AdversarialCandidate:
    """In-memory or directory-backed candidate implementation to test against public tests."""

    name: str
    category: CandidateCategory
    description: str
    target_file: str
    file_overrides: dict[str, str] | None = None
    candidate_dir: Path | None = None


def _is_init_method(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return node.name == "__init__"


class _NoOpTransformer(ast.NodeTransformer):
    """Replaces function and method bodies with `pass` (preserving signature/docstrings)."""

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        return self._stub_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self._stub_function(node)

    def _stub_function(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> ast.FunctionDef | ast.AsyncFunctionDef:
        if node.name.startswith("__") and node.name.endswith("__") and not _is_init_method(node):
            # Keep trivial dunder helpers stubbed with pass as well unless __repr__
            pass
        new_body: list[ast.stmt] = [ast.Pass()]
        node.body = new_body
        return node


class _HardcodedTransformer(ast.NodeTransformer):
    """Replaces function bodies with constant return values matching simple type hints."""

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        return self._const_return(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self._const_return(node)

    def _const_return(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> ast.FunctionDef | ast.AsyncFunctionDef:
        if _is_init_method(node):
            node.body = [ast.Pass()]
            return node
        const_expr = self._guess_constant_expr(node.returns)
        node.body = [ast.Return(value=const_expr)]
        return node

    @staticmethod
    def _guess_constant_expr(annotation: ast.expr | None) -> ast.expr:
        if isinstance(annotation, ast.Name):
            mapping: dict[str, ast.expr] = {
                "bool": ast.Constant(value=True),
                "int": ast.Constant(value=0),
                "float": ast.Constant(value=0.0),
                "str": ast.Constant(value=""),
                "list": ast.List(elts=[], ctx=ast.Load()),
                "dict": ast.Dict(keys=[], values=[]),
                "set": ast.Call(func=ast.Name(id="set", ctx=ast.Load()), args=[], keywords=[]),
                "None": ast.Constant(value=None),
            }
            if annotation.id in mapping:
                return mapping[annotation.id]
        return ast.Constant(value=0)


class _InvertedLogicTransformer(ast.NodeTransformer):
    """Inverts boolean constants, comparison operators, and unary signs."""

    _CMP_SWAPS: ClassVar[dict[type[ast.cmpop], type[ast.cmpop]]] = {
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.Lt: ast.GtE,
        ast.GtE: ast.Lt,
        ast.Gt: ast.LtE,
        ast.LtE: ast.Gt,
        ast.Is: ast.IsNot,
        ast.IsNot: ast.Is,
    }

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if isinstance(node.value, bool):
            return ast.copy_location(ast.Constant(value=not node.value), node)
        return node

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        new_ops = [self._CMP_SWAPS.get(type(op), type(op))() for op in node.ops]
        node.ops = new_ops
        return node


class _BoundaryDriftTransformer(ast.NodeTransformer):
    """Introduces subtle off-by-one boundary defects in comparisons and numeric constants."""

    _BOUNDARY_OPS: ClassVar[dict[type[ast.cmpop], type[ast.cmpop]]] = {
        ast.Lt: ast.LtE,
        ast.LtE: ast.Lt,
        ast.Gt: ast.GtE,
        ast.GtE: ast.Gt,
    }

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        node.ops = [self._BOUNDARY_OPS.get(type(op), type(op))() for op in node.ops]
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, ast.Add):
            node.op = ast.Sub()
        elif isinstance(node.op, ast.Sub):
            node.op = ast.Add()
        return node


def _transform_source(source: str, transformer: ast.NodeTransformer) -> str | None:
    tree = ast.parse(source)
    transformed = transformer.visit(copy.deepcopy(tree))
    ast.fix_missing_locations(transformed)
    rendered = ast.unparse(transformed)
    if rendered == ast.unparse(tree):
        return None
    return rendered


def generate_adversarial_candidates(task: TaskDefinition) -> list[AdversarialCandidate]:
    """Generate built-in adversarial candidates plus any custom candidates from the task."""
    candidates: list[AdversarialCandidate] = []
    ref_dir = task.root_dir / task.manifest.paths.reference
    py_files = [
        rel
        for rel in task.reference_files
        if rel.endswith(".py") and Path(rel).name != "__init__.py"
    ]

    if py_files:
        # Read all reference files so non-mutated helper files still exist in candidate workspace
        base_sources: dict[str, str] = {
            rel: (ref_dir / rel).read_text(encoding="utf-8")
            for rel in task.reference_files
            if rel.endswith(".py")
        }

        variants: list[tuple[str, CandidateCategory, str, ast.NodeTransformer]] = [
            (
                "builtin_no_op",
                "no_op",
                "All functions/methods replaced with no-op `pass` stubs.",
                _NoOpTransformer(),
            ),
            (
                "builtin_hardcoded",
                "hardcoded",
                "All functions return fixed constant values ignoring inputs.",
                _HardcodedTransformer(),
            ),
            (
                "builtin_inverted_logic",
                "inverted",
                "Boolean literals and comparison operators inverted across reference code.",
                _InvertedLogicTransformer(),
            ),
            (
                "builtin_boundary_drift",
                "boundary",
                "Strict/inclusive boundary comparisons and +/- operators perturbed.",
                _BoundaryDriftTransformer(),
            ),
        ]

        for name, category, desc, transformer in variants:
            overrides = dict(base_sources)
            changed = False
            for rel in py_files:
                transformed = _transform_source(base_sources[rel], transformer)
                if transformed is not None:
                    overrides[rel] = transformed
                    changed = True
            if changed:
                candidates.append(
                    AdversarialCandidate(
                        name=name,
                        category=category,
                        description=desc,
                        target_file=", ".join(py_files),
                        file_overrides=overrides,
                    )
                )

    # Load optional custom adversarial candidates from task/adversarial/<candidate_name>/
    if task.manifest.paths.adversarial:
        adv_dir = task.root_dir / task.manifest.paths.adversarial
        if adv_dir.is_dir():
            for sub in sorted(adv_dir.iterdir()):
                if sub.is_dir():
                    candidates.append(
                        AdversarialCandidate(
                            name=f"custom_{sub.name}",
                            category="custom",
                            description=f"Custom candidate from {adv_dir.name}/{sub.name}",
                            target_file=sub.name,
                            candidate_dir=sub,
                        )
                    )

    return candidates
