"""Repository layer for saving and querying TaskSentinel evaluations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from tasksentinel.models import QualityReport, TaskDefinition
from tasksentinel.persistence.db import session_scope
from tasksentinel.persistence.orm import (
    AgentAttemptRecord,
    EvaluationRunRecord,
    MutationResultRecord,
    ReportRecord,
    TaskRecord,
    TaskVersionRecord,
    TestExecutionRecord,
)


@dataclass
class RunSummaryRow:
    """Lightweight projection of a persisted evaluation run."""

    report_id: str
    task_slug: str
    version: str
    decision: str
    executor_mode: str
    mutation_score: float | None
    adversarial_detection_rate: float | None
    reproducible: bool
    created_at: datetime


class EvaluationRepository:
    """Data-access facade avoiding duplicate task/version entries."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def _get_or_create_task_version(
        self, session: Session, task: TaskDefinition
    ) -> TaskVersionRecord:
        task_row = session.scalar(
            select(TaskRecord).where(TaskRecord.task_slug == task.manifest.id)
        )
        if task_row is None:
            task_row = TaskRecord(
                task_slug=task.manifest.id,
                title=task.manifest.title,
                language=task.manifest.language,
                author=task.manifest.author,
            )
            session.add(task_row)
            session.flush()

        ver_row = session.scalar(
            select(TaskVersionRecord).where(
                TaskVersionRecord.task_id == task_row.id,
                TaskVersionRecord.version == task.manifest.version,
                TaskVersionRecord.content_hash == task.content_hash,
            )
        )
        if ver_row is None:
            ver_row = TaskVersionRecord(
                task_id=task_row.id,
                version=task.manifest.version,
                content_hash=task.content_hash,
                difficulty_declared=task.manifest.difficulty_declared,
            )
            session.add(ver_row)
            session.flush()
        return ver_row

    def save_report(self, task: TaskDefinition, report: QualityReport) -> None:
        """Persist a complete `QualityReport` and its child execution records."""
        with session_scope(self.session_factory) as session:
            ver_row = self._get_or_create_task_version(session, task)
            run_row = EvaluationRunRecord(
                report_id=report.report_id,
                task_version_id=ver_row.id,
                executor_mode=report.executor_mode,
                decision=report.decision,
                structural_valid=report.indicators.structural_valid,
                starter_anomaly=report.starter_check.anomaly_detected,
                reference_passed=report.indicators.reference_passes,
                reproducible=report.indicators.reproducible,
                adversarial_detection_rate=report.indicators.adversarial_detection_rate,
                mutation_score=report.indicators.mutation_score,
                line_coverage_percent=report.indicators.line_coverage_percent,
                estimated_difficulty=report.difficulty.estimated_tier,
                heuristic_composite_index=report.indicators.heuristic_composite_index,
            )
            session.add(run_row)
            session.flush()

            if report.starter_check.execution is not None:
                ex = report.starter_check.execution
                session.add(
                    TestExecutionRecord(
                        run_id=run_row.id,
                        phase="starter",
                        label="starter",
                        passed=ex.passed,
                        timed_out=ex.timed_out,
                        exit_code=ex.exit_code,
                        duration_seconds=ex.duration_seconds,
                    )
                )

            if report.reference_check.execution is not None:
                ex = report.reference_check.execution
                session.add(
                    TestExecutionRecord(
                        run_id=run_row.id,
                        phase="reference",
                        label="reference",
                        passed=ex.passed,
                        timed_out=ex.timed_out,
                        exit_code=ex.exit_code,
                        duration_seconds=ex.duration_seconds,
                    )
                )

            for adv in report.adversarial.results:
                session.add(
                    TestExecutionRecord(
                        run_id=run_row.id,
                        phase="adversarial",
                        label=adv.name,
                        passed=adv.passed_tests,
                        timed_out=adv.timed_out,
                        exit_code=adv.exit_code,
                        duration_seconds=adv.duration_seconds,
                    )
                )

            for rep in report.reproducibility.runs:
                session.add(
                    TestExecutionRecord(
                        run_id=run_row.id,
                        phase="reproducibility",
                        label=f"run_{rep.run_index}",
                        passed=rep.passed,
                        timed_out=rep.timed_out,
                        exit_code=rep.exit_code,
                        duration_seconds=rep.duration_seconds,
                    )
                )

            for mutant in report.mutation.mutants:
                session.add(
                    MutationResultRecord(
                        run_id=run_row.id,
                        mutant_id=mutant.mutant_id,
                        file_path=mutant.file_path,
                        line=mutant.line,
                        operator=mutant.operator,
                        status=mutant.status,
                        duration_seconds=mutant.duration_seconds,
                    )
                )

            for attempt in report.agent_evaluation.attempts:
                session.add(
                    AgentAttemptRecord(
                        run_id=run_row.id,
                        attempt_index=attempt.attempt_index,
                        provider=attempt.provider,
                        model=attempt.model,
                        succeeded=attempt.succeeded,
                        patch_applied=attempt.patch_applied,
                        duration_seconds=attempt.duration_seconds,
                        tokens_used=attempt.tokens_used,
                    )
                )

            session.add(
                ReportRecord(
                    run_id=run_row.id,
                    report_json=report.model_dump_json(indent=2),
                )
            )

    def list_runs(self, *, task_slug: str | None = None, limit: int = 20) -> list[RunSummaryRow]:
        """Return recent evaluation runs ordered newest-first."""
        with session_scope(self.session_factory) as session:
            stmt = (
                select(
                    EvaluationRunRecord,
                    TaskVersionRecord.version,
                    TaskRecord.task_slug,
                )
                .join(
                    TaskVersionRecord, EvaluationRunRecord.task_version_id == TaskVersionRecord.id
                )
                .join(TaskRecord, TaskVersionRecord.task_id == TaskRecord.id)
                .order_by(desc(EvaluationRunRecord.created_at), desc(EvaluationRunRecord.id))
                .limit(limit)
            )
            if task_slug:
                stmt = stmt.where(TaskRecord.task_slug == task_slug)

            rows = session.execute(stmt).all()
            return [
                RunSummaryRow(
                    report_id=run_rec.report_id,
                    task_slug=slug,
                    version=ver,
                    decision=run_rec.decision,
                    executor_mode=run_rec.executor_mode,
                    mutation_score=run_rec.mutation_score,
                    adversarial_detection_rate=run_rec.adversarial_detection_rate,
                    reproducible=run_rec.reproducible,
                    created_at=run_rec.created_at,
                )
                for run_rec, ver, slug in rows
            ]

    def get_report(self, report_id: str) -> QualityReport | None:
        """Retrieve a full `QualityReport` by `report_id`."""
        with session_scope(self.session_factory) as session:
            stmt = (
                select(ReportRecord.report_json)
                .join(EvaluationRunRecord, ReportRecord.run_id == EvaluationRunRecord.id)
                .where(EvaluationRunRecord.report_id == report_id)
            )
            raw = session.scalar(stmt)
            if raw is None:
                return None
            return QualityReport.model_validate_json(raw)
