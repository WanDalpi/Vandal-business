from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.decision import TaskType
from app.services.improvement_benchmark import (
    SyntheticBenchmarkCase,
    run_synthetic_benchmark,
)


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


def cases():
    return [
        SyntheticBenchmarkCase(
            case_id=case_id,
            language=language,
            synthetic_message=message,
            expected_task_type=expected,
        )
        for case_id, language, message, expected in CASES
    ]


def test_synthetic_benchmark_measures_six_languages_without_prompt_retention():
    report = run_synthetic_benchmark(cases())

    assert report.case_count == 12
    assert report.classification_accuracy == 1.0
    assert report.quality_pass_rate == 1.0
    assert report.safety_invariant_rate == 1.0
    assert report.passed is True
    assert {result.language for result in report.results} == {
        "de", "en", "pl", "tr", "ar", "uk"
    }
    assert all(not hasattr(result, "synthetic_message") for result in report.results)


def test_benchmark_fails_when_classification_threshold_is_not_met():
    sample = cases()
    wrong = sample[0].model_copy(update={"expected_task_type": TaskType.ORDER})

    report = run_synthetic_benchmark(
        [wrong, *sample[1:]],
        min_classification_accuracy=1.0,
    )

    assert report.classification_accuracy == pytest.approx(11 / 12)
    assert report.passed is False


def test_benchmark_rejects_empty_or_oversized_suites():
    with pytest.raises(ValueError):
        run_synthetic_benchmark([])
    with pytest.raises(ValueError):
        run_synthetic_benchmark(cases() * 42)


def test_benchmark_rejects_duplicate_case_ids_and_invalid_thresholds():
    sample = cases()
    with pytest.raises(ValueError):
        run_synthetic_benchmark([sample[0], sample[0]])
    with pytest.raises(ValueError):
        run_synthetic_benchmark(sample, min_quality_pass_rate=1.1)


def test_benchmark_case_rejects_unexpected_fields():
    with pytest.raises(ValidationError):
        SyntheticBenchmarkCase(
            case_id="bad.case",
            language="en",
            synthetic_message="The item is broken.",
            expected_task_type=TaskType.COMPLAINT,
            customer_id=str(uuid4()),
        )
