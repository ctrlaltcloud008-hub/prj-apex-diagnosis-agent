"""Behavior tests for last-resort reasoning discipline."""

import asyncio

from diagnosis_agent import diagnose as diagnose_module
from diagnosis_agent import models
from tests import fakes
from tests.test_diagnose import _eval, _hyp, _request


def _run(request, model, collector, sink=None) -> models.DiagnosisReport:
    return asyncio.run(
        diagnose_module.diagnose(request, model, collector, sink=sink)
    )


def _hint(resolution_id: str) -> models.ResolutionCandidate:
    return models.ResolutionCandidate(
        resolution_id=resolution_id,
        failure_fingerprint="fp-1",
        intrinsically_safe=True,
        success_rate=0.9,
        applied_count=5,
    )


def test_confirming_cache_hint_is_tested_before_any_novel_hypothesis() -> None:
    # The model provides only an evaluation; if a hint confirms, the model's
    # hypothesis generation is never invoked.
    model = fakes.ScriptedReasoningModel(
        hypotheses=[],
        evaluations=[_eval(models.Verdict.CONFIRMED, 0.9)],
    )
    sink = fakes.RecordingSink()

    _run(
        _request(cache_hints=(_hint("res-1"),)),
        model,
        fakes.RecordingDataCollector(),
        sink,
    )

    assert model.form_calls == 0
    first_evidence = sink.reports[0].evidence[0]
    assert "res-1" in first_evidence.supported_hypothesis


def test_without_cache_hints_normal_hypothesis_generation_runs() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a")],
        evaluations=[_eval(models.Verdict.CONFIRMED, 0.9)],
    )

    _run(_request(cache_hints=()), model, fakes.RecordingDataCollector())

    assert model.form_calls == 1


def test_action_in_negative_context_is_not_re_proposed() -> None:
    safe_action = models.RemediationAction(
        action_type="restart_deployment",
        parameters={"deployment": "transcode-worker"},
        intrinsically_safe=True,
        supported=True,
    )
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a")],
        evaluations=[
            models.Evaluation(
                verdict=models.Verdict.CONFIRMED,
                confidence=0.95,
                recommended_action=safe_action,
                tokens_used=300,
            )
        ],
    )

    report = _run(
        _request(negative_context=("restart_deployment",)),
        model,
        fakes.RecordingDataCollector(),
    )

    assert report.action is None


def test_enrichment_availability_adds_no_evidence_on_its_own() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a")],
        evaluations=[_eval(models.Verdict.CONFIRMED, 0.9)],
    )
    sink = fakes.RecordingSink()

    _run(
        _request(enrichment=models.EnrichmentResult(available=True)),
        model,
        fakes.RecordingDataCollector(),
        sink,
    )

    # Only the single tested hypothesis is in the chain; enrichment being
    # available did not inject a Correlation Candidate as fact.
    assert len(sink.reports[0].evidence) == 1
