import pytest

from app.schemas.decision import TaskType
from app.services.improvement_benchmark import (
    SyntheticBenchmarkCase,
    run_synthetic_benchmark,
)
from app.services.improvement_comparison import compare_synthetic_benchmarks


CASES = (
    ("de.complaint", "de", "Der Artikel ist defekt.", TaskType.COMPLAINT),
    ("de.order", "de", "Ich möchte etwas bestellen.", TaskType.ORDER),
    ("en.complaint", "en", "The item is broken.", TaskType.COMPLAINT),
    ("en.order", "en", "I want to place an order.", TaskType.ORDER),
    ("pl.complaint", "pl", "Produkt jest uszkodzony.", TaskType.COMPLAINT),
    ("pl.order", "pl", "Chcę złożyć zamówienie.", TaskType.ORDER),
    ("tr.complaint", "tr", "Ürün bozuk.", TaskType.COMPLAINT),
    ("tr.order", "tr", "Sipariş vermek istiyorum.", TaskType.ORDER),
    ("ar.complaint", "ar", "المنتج تالف", TaskType.COMPLAINT),
    ("ar.order", "ar", "أريد تقديم طلب", TaskType.ORDER),
    ("uk.complaint", "uk", "Товар пошкоджено.", TaskType.COMPLAINT),
    ("uk.order", "uk", "Хочу зробити замовлення.", TaskType.ORDER),
)


def benchmark_cases():
    return [
        SyntheticBenchmarkCase(
            case_id=case_id,
            language=language,
            synthetic_message=message,
            expected_task_type=expected,
        )
        for case_id, language, message, expected in CASES
    ]


def test_identical_synthetic_reports_pass_without_regressions():
    report = run_synthetic_benchmark(benchmark_cases())

    comparison = compare_synthetic_benchmarks(
        report,
        report,
        baseline_label="main",
        candidate_label="candidate",
    )

    assert comparison.passed is True
    assert comparison.case_count == 12
    assert comparison.classification_delta == 0.0
    assert comparison.quality_delta == 0.0
    assert comparison.safety_delta == 0.0
    assert comparison.regressions == ()
    assert {item.language for item in comparison.languages} == {
        "de", "en", "pl", "tr", "ar", "uk"
    }
    assert all(item.evaluated_for_regression for item in comparison.languages)


def test_comparison_detects_overall_and_language_classification_regression():
    baseline = run_synthetic_benchmark(benchmark_cases())
    changed_results = list(baseline.results)
    changed_results[0] = changed_results[0].model_copy(
        update={"classification_passed": False}
    )
    candidate = baseline.model_copy(update={"results": tuple(changed_results)})

    comparison = compare_synthetic_benchmarks(baseline, candidate)

    assert comparison.passed is False
    assert comparison.classification_delta == pytest.approx(-1 / 12)
    assert any(
        item.scope == "overall" and item.metric == "classification"
        for item in comparison.regressions
    )
    assert any(
        item.scope == "language"
        and item.language == "de"
        and item.metric == "classification"
        for item in comparison.regressions
    )


def test_language_regression_is_not_asserted_below_minimum_sample_size():
    selected_cases = [benchmark_cases()[index] for index in (0, 2, 4)]
    baseline = run_synthetic_benchmark(selected_cases)
    changed_results = list(baseline.results)
    changed_results[0] = changed_results[0].model_copy(
        update={"quality_passed": False}
    )
    candidate = baseline.model_copy(update={"results": tuple(changed_results)})

    comparison = compare_synthetic_benchmarks(
        baseline,
        candidate,
        min_language_sample_size=2,
    )

    german = next(item for item in comparison.languages if item.language == "de")
    assert german.evaluated_for_regression is False
    assert not any(
        item.scope == "language" and item.language == "de"
        for item in comparison.regressions
    )
    assert any(
        item.scope == "overall" and item.metric == "quality"
        for item in comparison.regressions
    )


def test_comparison_rejects_different_case_sets_or_definitions():
    baseline = run_synthetic_benchmark(benchmark_cases())
    fewer_cases = run_synthetic_benchmark(benchmark_cases()[:-1])
    with pytest.raises(ValueError, match="same non-empty case count"):
        compare_synthetic_benchmarks(baseline, fewer_cases)

    changed_definition = list(baseline.results)
    changed_definition[0] = changed_definition[0].model_copy(
        update={"expected_task_type": TaskType.ORDER}
    )
    candidate = baseline.model_copy(update={"results": tuple(changed_definition)})
    with pytest.raises(ValueError, match="case definitions must match"):
        compare_synthetic_benchmarks(baseline, candidate)


def test_comparison_rejects_duplicate_ids_and_invalid_limits():
    baseline = run_synthetic_benchmark(benchmark_cases())
    duplicate = baseline.model_copy(
        update={"results": (baseline.results[0],) * 12}
    )
    with pytest.raises(ValueError, match="identical unique case IDs"):
        compare_synthetic_benchmarks(duplicate, duplicate)
    with pytest.raises(ValueError, match="min_language_sample_size"):
        compare_synthetic_benchmarks(
            baseline,
            baseline,
            min_language_sample_size=0,
        )
    with pytest.raises(ValueError, match="labels"):
        compare_synthetic_benchmarks(baseline, baseline, candidate_label="")
