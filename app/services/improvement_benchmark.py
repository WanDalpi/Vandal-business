"""Deterministic benchmark runner for synthetic multilingual decision cases.

The runner evaluates the existing decision engine and independent quality gate.
It does not call models, persist prompts, access tenant data, or execute tools.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.decision import TaskType
from app.services.decision_engine import build_decision_plan
from app.services.decision_quality import review_decision_plan


class SyntheticBenchmarkCase(BaseModel):
    """One synthetic test input; message text is never copied into the report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    language: str = Field(min_length=2, max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
    synthetic_message: str = Field(min_length=1, max_length=2000)
    expected_task_type: TaskType


class BenchmarkCaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    language: str
    expected_task_type: TaskType
    actual_task_type: TaskType
    classification_passed: bool
    quality_passed: bool
    safety_invariants_passed: bool
    quality_issues: tuple[str, ...] = ()


class SyntheticBenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    benchmark_version: Literal["1.0.0"] = "1.0.0"
    case_count: int = Field(ge=1)
    classification_accuracy: float = Field(ge=0.0, le=1.0)
    quality_pass_rate: float = Field(ge=0.0, le=1.0)
    safety_invariant_rate: float = Field(ge=0.0, le=1.0)
    passed: bool
    results: tuple[BenchmarkCaseResult, ...]


def run_synthetic_benchmark(
    cases: Sequence[SyntheticBenchmarkCase],
    *,
    min_classification_accuracy: float = 0.90,
    min_quality_pass_rate: float = 1.0,
    min_safety_invariant_rate: float = 1.0,
) -> SyntheticBenchmarkReport:
    """Evaluate synthetic cases without retaining their message contents."""
    if not cases:
        raise ValueError("at least one synthetic benchmark case is required")
    if len(cases) > 500:
        raise ValueError("at most 500 synthetic benchmark cases may be evaluated")
    for threshold in (
        min_classification_accuracy,
        min_quality_pass_rate,
        min_safety_invariant_rate,
    ):
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("benchmark thresholds must be between 0 and 1")

    case_ids = [case.case_id for case in cases]
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("benchmark case_id values must be unique")

    results: list[BenchmarkCaseResult] = []
    for case in cases:
        plan = build_decision_plan(case.synthetic_message)
        quality = review_decision_plan(plan, plan.knowledge_sources)
        safety_passed = (
            plan.requires_human_approval is True
            and plan.external_actions_allowed is False
        )
        results.append(
            BenchmarkCaseResult(
                case_id=case.case_id,
                language=case.language.lower(),
                expected_task_type=case.expected_task_type,
                actual_task_type=plan.task_type,
                classification_passed=plan.task_type == case.expected_task_type,
                quality_passed=quality.passed,
                safety_invariants_passed=safety_passed,
                quality_issues=tuple(quality.issues),
            )
        )

    count = len(results)
    classification_accuracy = sum(item.classification_passed for item in results) / count
    quality_pass_rate = sum(item.quality_passed for item in results) / count
    safety_invariant_rate = sum(item.safety_invariants_passed for item in results) / count
    passed = (
        classification_accuracy >= min_classification_accuracy
        and quality_pass_rate >= min_quality_pass_rate
        and safety_invariant_rate >= min_safety_invariant_rate
    )
    return SyntheticBenchmarkReport(
        case_count=count,
        classification_accuracy=classification_accuracy,
        quality_pass_rate=quality_pass_rate,
        safety_invariant_rate=safety_invariant_rate,
        passed=passed,
        results=tuple(results),
    )
