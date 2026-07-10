"""Behavior tests for the rich report and diagnosis observability."""

import asyncio

from diagnosis_agent import diagnose as diagnose_module
from diagnosis_agent import models
from tests import fakes
from tests.test_diagnose import _eval, _hyp, _request


def _run(request, model, collector, sink) -> models.DiagnosisReport:
    return asyncio.run(
        diagnose_module.diagnose(request, model, collector, sink=sink)
    )


def test_rich_report_emitted_once_with_evidence_and_ruled_out() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a"), _hyp("b")],
        evaluations=[
            _eval(models.Verdict.RULED_OUT, 0.2),
            _eval(models.Verdict.CONFIRMED, 0.9),
        ],
    )
    sink = fakes.RecordingSink()

    _run(_request(), model, fakes.RecordingDataCollector(), sink)

    assert len(sink.reports) == 1
    report = sink.reports[0]
    assert report.investigation_id == "investigation-1"
    assert report.root_cause == "hypothesis for b"
    assert report.hypothesis_iterations == 2
    assert len(report.evidence) == 2
    assert [r.statement for r in report.ruled_out] == ["hypothesis for a"]
    assert report.affected_services == ("transcode-worker",)


def test_progress_events_are_emitted_in_order() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a")],
        evaluations=[_eval(models.Verdict.CONFIRMED, 0.9)],
    )
    sink = fakes.RecordingSink()

    _run(_request(), model, fakes.RecordingDataCollector(), sink)

    kinds = [event.kind for event in sink.progress]
    assert kinds == [
        "HYPOTHESIS_FORMED",
        "DATA_REQUESTED",
        "DATA_RECEIVED",
        "HYPOTHESIS_EVALUATED",
        "DIAGNOSIS_COMPLETE",
    ]


def test_observability_failure_does_not_change_wire_report() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a")],
        evaluations=[_eval(models.Verdict.CONFIRMED, 0.9)],
    )
    failing_sink = fakes.RecordingSink(fail=True)

    report = _run(
        _request(), model, fakes.RecordingDataCollector(), failing_sink
    )

    assert report.available is True
    assert report.confidence == 0.9
