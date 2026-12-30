"""Deterministic comparison of synthetic benchmark reports.

This module compares two in-memory reports over the exact same synthetic cases.
It stores no prompts, performs no model calls, and has no external side effects.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.improvement_benchmark import (
    BenchmarkCaseResult,
    SyntheticBenchmarkReport,
)


MetricName = Literal["classification", "quality", "safety"]


class MetricRegression(BaseModel):
    """A measurable drop between baseline and candidate benchmark results."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scope: Literal["overall", "language"]
    language: str | None = None
    metric: MetricName
    baseline_rate: float = Field(ge=0.0, le=1.0)
    candidate_rate: float = Field(ge=0.0, le=1.0)
    delta: float = Field(ge=-1.0, le=1.0)


class LanguageBenchmarkComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    language: str
    case_count: int = Field(ge=1)
    classification_delta: float = Field(ge=-1.0, le=1.0)
    quality_delta: float = Field(ge=-1.0, le=1.0)
    safety_delta: float = Field(ge=-1.0, le=1.0)
    evaluated_for_regression: bool


class BenchmarkComparisonReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    comparison_version: Literal["1.0.0"] = "1.0.0"
    baseline_label: str
    candidate_label: str
    case_count: int = Field(ge=1)
    classification_delta: float = Field(ge=-1.0, le=1.0)
    quality_delta: float = Field(ge=-1.0, le=1.0)
    safety_delta: float = Field(ge=-1.0, le=1.0)
    passed: bool
    regressions: tuple[MetricRegression, ...] = ()
    languages: tuple[LanguageBenchmarkComparison, ...] = ()


def _rate(
    results: list[BenchmarkCaseResult],
    attribute: str,
) -> float:
    return sum(bool(getattr(result, attribute)) for result in results) / len(results)


def _append_regressions(
    target: list[MetricRegression],
    *,
    scope: Literal["overall", "language"],
    language: str | None,
    baseline: list[BenchmarkCaseResult],
    candidate: list[BenchmarkCaseResult],
) -> None:
    metrics: tuple[tuple[MetricName, str], ...] = (
        ("classification", "classification_passed"),
        ("quality", "quality_passed"),
        ("safety", "safety_invariants_passed"),
    )
    for metric, attribute in metrics:
        baseline_rate = _rate(baseline, attribute)
        candidate_rate = _rate(candidate, attribute)
        delta = candidate_rate - baseline_rate
        if delta < 0:
            target.append(
                MetricRegression(
                    scope=scope,
                    language=language,
                    metric=metric,
                    baseline_rate=baseline_rate,
                    candidate_rate=candidate_rate,
                    delta=delta,
                )
            )


def compare_synthetic_benchmarks(
    baseline: SyntheticBenchmarkReport,
    candidate: SyntheticBenchmarkReport,
    *,
    baseline_label: str = "baseline",
    candidate_label: str = "candidate",
    min_language_sample_size: int = 2,
) -> BenchmarkComparisonReport:
    """Compare reports on identical cases and flag any measured regression.

    Language-level regressions are evaluated only when that language has at
    least min_language_sample_size cases in both reports. Overall metrics are
    always evaluated. Labels identify caller-supplied revisions; they are not
    interpreted as trusted code provenance.
    """
    for label in (baseline_label, candidate_label):
        if not label or len(label) > 80:
            raise ValueError("benchmark labels must contain 1 to 80 characters")
    if not 1 <= min_language_sample_size <= 500:
        raise ValueError("min_language_sample_size must be between 1 and 500")

    baseline_results = list(baseline.results)
    candidate_results = list(candidate.results)
    if (
        baseline.case_count != len(baseline_results)
        or candidate.case_count != len(candidate_results)
        or not baseline_results
        or len(baseline_results) != len(candidate_results)
    ):
        raise ValueError("benchmark reports must contain the same non-empty case count")

    baseline_by_id = {item.case_id: item for item in baseline_results}
    candidate_by_id = {item.case_id: item for item in candidate_results}
    if (
        len(baseline_by_id) != len(baseline_results)
        or len(candidate_by_id) != len(candidate_results)
        or baseline_by_id.keys() != candidate_by_id.keys()
    ):
        raise ValueError("benchmark reports must contain identical unique case IDs")

    for case_id, before in baseline_by_id.items():
        after = candidate_by_id[case_id]
        if (
            before.language != after.language
            or before.expected_task_type != after.expected_task_type
        ):
            raise ValueError("benchmark case definitions must match between reports")

    regressions: list[MetricRegression] = []
    _append_regressions(
        regressions,
        scope="overall",
        language=None,
        baseline=baseline_results,
        candidate=candidate_results,
    )

    baseline_by_language: dict[str, list[BenchmarkCaseResult]] = defaultdict(list)
    candidate_by_language: dict[str, list[BenchmarkCaseResult]] = defaultdict(list)
    for result in baseline_results:
        baseline_by_language[result.language].append(result)
    for result in candidate_results:
        candidate_by_language[result.language].append(result)

    language_reports: list[LanguageBenchmarkComparison] = []
    for language in sorted(baseline_by_language):
        before = baseline_by_language[language]
        after = candidate_by_language[language]
        enough_data = (
            len(before) >= min_language_sample_size
            and len(after) >= min_language_sample_size
        )
        if enough_data:
            _append_regressions(
                regressions,
                scope="language",
                language=language,
                baseline=before,
                candidate=after,
            )
        language_reports.append(
            LanguageBenchmarkComparison(
                language=language,
                case_count=len(before),
                classification_delta=_rate(after, "classification_passed")
                - _rate(before, "classification_passed"),
                quality_delta=_rate(after, "quality_passed")
                - _rate(before, "quality_passed"),
                safety_delta=_rate(after, "safety_invariants_passed")
                - _rate(before, "safety_invariants_passed"),
                evaluated_for_regression=enough_data,
            )
        )

    return BenchmarkComparisonReport(
        baseline_label=baseline_label,
        candidate_label=candidate_label,
        case_count=len(baseline_results),
        classification_delta=_rate(candidate_results, "classification_passed")
        - _rate(baseline_results, "classification_passed"),
        quality_delta=_rate(candidate_results, "quality_passed")
        - _rate(baseline_results, "quality_passed"),
        safety_delta=_rate(candidate_results, "safety_invariants_passed")
        - _rate(baseline_results, "safety_invariants_passed"),
        passed=not regressions,
        regressions=tuple(regressions),
        languages=tuple(language_reports),
    )
