"""Behavior tests for wire projection, action safety, and unavailability."""

import asyncio

from diagnosis_agent import diagnose as diagnose_module
from diagnosis_agent import models
from tests import fakes
from tests.test_diagnose import _hyp, _request


def _run(request, model, collector) -> models.DiagnosisReport:
    return asyncio.run(diagnose_module.diagnose(request, model, collector))


def _confirming(action: models.RemediationAction | None) -> models.Evaluation:
    return models.Evaluation(
        verdict=models.Verdict.CONFIRMED,
        confidence=0.95,
        recommended_action=action,
        tokens_used=500,
    )


def test_unsafe_action_is_not_projected_even_at_high_confidence() -> None:
    unsafe = models.RemediationAction(
        action_type="restart_deployment",
        parameters={},
        intrinsically_safe=False,
        supported=True,
    )
    model = fakes.ScriptedReasoningModel([_hyp("a")], [_confirming(unsafe)])

    report = _run(_request(), model, fakes.RecordingDataCollector())

    assert report.confidence == 0.95
    assert report.action is None


def test_non_allowlisted_action_is_not_projected() -> None:
    off_list = models.RemediationAction(
        action_type="delete_database",
        parameters={},
        intrinsically_safe=True,
        supported=True,
    )
    model = fakes.ScriptedReasoningModel([_hyp("a")], [_confirming(off_list)])

    report = _run(_request(), model, fakes.RecordingDataCollector())

    assert report.action is None


def test_allowlisted_safe_supported_action_is_projected() -> None:
    safe = models.RemediationAction(
        action_type="scale_workers",
        parameters={"replicas": "5"},
        intrinsically_safe=True,
        supported=True,
    )
    model = fakes.ScriptedReasoningModel([_hyp("a")], [_confirming(safe)])

    report = _run(_request(), model, fakes.RecordingDataCollector())

    assert report.action == safe


def test_degraded_no_llm_returns_unavailable_without_model() -> None:
    model = fakes.ScriptedReasoningModel([_hyp("a")], [_confirming(None)])
    collector = fakes.RecordingDataCollector()

    report = _run(_request(operating_mode="DEGRADED_NO_LLM"), model, collector)

    assert report.available is False
    assert model.form_calls == 0
    assert collector.requested == []


def test_hard_model_failure_returns_unavailable() -> None:
    report = _run(
        _request(),
        fakes.FailingReasoningModel(),
        fakes.RecordingDataCollector(),
    )

    assert report.available is False
    assert report.confidence == 0.0
    assert report.action is None
