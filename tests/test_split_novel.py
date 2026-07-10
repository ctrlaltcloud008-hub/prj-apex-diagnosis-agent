"""Behavior tests for split-recommended and novel-pattern detection."""

import asyncio

from diagnosis_agent import diagnose as diagnose_module
from diagnosis_agent import models
from tests import fakes
from tests.test_diagnose import _hyp, _request


def _run(request, model, collector, sink=None) -> models.DiagnosisReport:
    return asyncio.run(
        diagnose_module.diagnose(request, model, collector, sink=sink)
    )


def _two_alert_request() -> models.DiagnosisRequest:
    return _request(
        alerts=(
            models.AlertRecord(
                alert_record_id="alert-a",
                service_name="service-a",
                alert_name="x",
                condition_name="c",
                error_code="E",
                resource_type="cloud_run_revision",
            ),
            models.AlertRecord(
                alert_record_id="alert-b",
                service_name="service-b",
                alert_name="y",
                condition_name="c",
                error_code="E",
                resource_type="cloud_run_revision",
            ),
        )
    )


def test_distinct_causes_recommend_a_split_with_partition() -> None:
    evaluation = models.Evaluation(
        verdict=models.Verdict.CONFIRMED,
        confidence=0.9,
        split_recommended=True,
        proposed_alert_groups=(("alert-a",), ("alert-b",)),
        tokens_used=400,
    )
    model = fakes.ScriptedReasoningModel([_hyp("a")], [evaluation])
    sink = fakes.RecordingSink()

    _run(_two_alert_request(), model, fakes.RecordingDataCollector(), sink)

    rich = sink.reports[0]
    assert rich.split_recommended is True
    assert rich.proposed_alert_groups == (("alert-a",), ("alert-b",))


def test_split_projects_as_non_actionable_escalation() -> None:
    action = models.RemediationAction(
        action_type="restart_deployment",
        parameters={},
        intrinsically_safe=True,
        supported=True,
    )
    evaluation = models.Evaluation(
        verdict=models.Verdict.CONFIRMED,
        confidence=0.95,
        recommended_action=action,
        split_recommended=True,
        proposed_alert_groups=(("alert-a",), ("alert-b",)),
        tokens_used=400,
    )
    model = fakes.ScriptedReasoningModel([_hyp("a")], [evaluation])

    report = _run(_two_alert_request(), model, fakes.RecordingDataCollector())

    assert report.action is None


def test_novel_pattern_is_flagged_with_a_description() -> None:
    evaluation = models.Evaluation(
        verdict=models.Verdict.CONFIRMED,
        confidence=0.85,
        novel_pattern=True,
        novel_pattern_description="unseen KEDA scaling deadlock",
        tokens_used=300,
    )
    model = fakes.ScriptedReasoningModel([_hyp("a")], [evaluation])
    sink = fakes.RecordingSink()

    _run(_request(), model, fakes.RecordingDataCollector(), sink)

    rich = sink.reports[0]
    assert rich.novel_pattern is True
    assert rich.novel_pattern_description == "unseen KEDA scaling deadlock"
