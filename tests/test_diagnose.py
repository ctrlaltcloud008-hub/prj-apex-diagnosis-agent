"""Behavior tests for the bounded diagnosis application entrypoint."""

import asyncio

from diagnosis_agent import diagnose as diagnose_module
from diagnosis_agent import models
from tests import fakes


def _request(**overrides) -> models.DiagnosisRequest:
    """Builds a DiagnosisRequest with sensible defaults for tests."""
    defaults = dict(
        investigation_id="investigation-1",
        alerts=(
            models.AlertRecord(
                alert_record_id="alert-a",
                service_name="transcode-worker",
                alert_name="latency",
                condition_name="slow",
                error_code="DEADLINE_EXCEEDED",
                resource_type="cloud_run_revision",
            ),
        ),
        enrichment=models.EnrichmentResult(available=True),
        cache_hints=(),
        negative_context=(),
        operating_mode="FULL",
        token_budget=50_000,
    )
    defaults.update(overrides)
    return models.DiagnosisRequest(**defaults)


def _run(request, model, collector) -> models.DiagnosisReport:
    """Drives the async entrypoint from a synchronous test body."""
    return asyncio.run(diagnose_module.diagnose(request, model, collector))


def test_single_pass_diagnosis_returns_available_report() -> None:
    hypothesis = models.Hypothesis(
        statement="transcode-worker is timing out on Spanner reads",
        evidence_request=models.EvidenceRequest(
            request_id="ev-1",
            source="logging",
            query_type="error_logs",
            params={"service": "transcode-worker"},
            priority="blocking",
        ),
    )
    evaluation = models.Evaluation(
        verdict=models.Verdict.CONFIRMED,
        confidence=0.86,
        tokens_used=1200,
    )
    model = fakes.ScriptedReasoningModel([hypothesis], [evaluation])
    collector = fakes.RecordingDataCollector()

    report = _run(_request(), model, collector)

    assert report.available is True
    assert report.confidence == 0.86
    assert report.token_budget_used == 1200
    # The agent gathered evidence via the Data Collector seam.
    assert [r.request_id for r in collector.requested] == ["ev-1"]


def _hyp(request_id: str) -> models.Hypothesis:
    """Builds a hypothesis whose evidence request has a stable id."""
    return models.Hypothesis(
        statement=f"hypothesis for {request_id}",
        evidence_request=models.EvidenceRequest(
            request_id=request_id,
            source="logging",
            query_type="error_logs",
            params={},
            priority="blocking",
        ),
    )


def _eval(verdict: models.Verdict, confidence: float) -> models.Evaluation:
    """Builds an evaluation with the given verdict and confidence."""
    return models.Evaluation(
        verdict=verdict, confidence=confidence, tokens_used=100
    )


def test_loop_stops_when_confidence_reaches_threshold() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a"), _hyp("b"), _hyp("c")],
        evaluations=[
            _eval(models.Verdict.REQUIRES_MORE_DATA, 0.4),
            _eval(models.Verdict.RULED_OUT, 0.2),
            _eval(models.Verdict.CONFIRMED, 0.88),
        ],
    )
    collector = fakes.RecordingDataCollector()

    report = _run(_request(), model, collector)

    assert model.form_calls == 3
    assert report.available is True
    assert report.confidence == 0.88


def test_loop_stops_after_five_iterations_without_confirmation() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp(f"h{i}") for i in range(5)],
        evaluations=[
            _eval(models.Verdict.REQUIRES_MORE_DATA, 0.3) for _ in range(5)
        ],
    )
    collector = fakes.RecordingDataCollector()

    report = _run(_request(), model, collector)

    assert model.form_calls == 5
    assert report.available is True
    assert report.confidence < 0.80


def test_ruled_out_and_requires_more_data_advance_hypotheses() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a"), _hyp("b")],
        evaluations=[
            _eval(models.Verdict.RULED_OUT, 0.1),
            _eval(models.Verdict.CONFIRMED, 0.9),
        ],
    )
    collector = fakes.RecordingDataCollector()

    _run(_request(), model, collector)

    assert model.form_calls == 2
    assert [r.request_id for r in collector.requested] == ["a", "b"]


def test_report_confidence_is_the_best_evaluation_confidence() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp(f"h{i}") for i in range(5)],
        evaluations=[
            _eval(models.Verdict.REQUIRES_MORE_DATA, 0.55),
            _eval(models.Verdict.RULED_OUT, 0.2),
            _eval(models.Verdict.REQUIRES_MORE_DATA, 0.7),
            _eval(models.Verdict.RULED_OUT, 0.1),
            _eval(models.Verdict.REQUIRES_MORE_DATA, 0.6),
        ],
    )
    collector = fakes.RecordingDataCollector()

    report = _run(_request(), model, collector)

    assert report.confidence == 0.7


def _eval_tokens(confidence: float, tokens: int) -> models.Evaluation:
    """Builds a non-confirming evaluation using a set token count."""
    return models.Evaluation(
        verdict=models.Verdict.REQUIRES_MORE_DATA,
        confidence=confidence,
        tokens_used=tokens,
    )


def test_loop_stops_requesting_evidence_below_token_floor() -> None:
    # budget 3000, 600 tokens/iter: iter1 -> 600 used (2400 left), iter2 ->
    # 1200 used (1800 left < 2000 floor) -> stop before a third iteration.
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp(f"h{i}") for i in range(5)],
        evaluations=[_eval_tokens(0.4, 600) for _ in range(5)],
    )
    collector = fakes.RecordingDataCollector()

    report = _run(_request(token_budget=3000), model, collector)

    assert model.form_calls == 2
    assert report.token_budget_used == 1200
    assert report.available is True


def test_token_budget_used_accumulates_across_iterations() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a"), _hyp("b")],
        evaluations=[
            _eval_tokens(0.4, 900),
            models.Evaluation(
                verdict=models.Verdict.CONFIRMED,
                confidence=0.9,
                tokens_used=700,
            ),
        ],
    )
    collector = fakes.RecordingDataCollector()

    report = _run(_request(token_budget=50_000), model, collector)

    assert report.token_budget_used == 1600


def test_budget_below_floor_yields_available_report_without_evidence() -> None:
    model = fakes.ScriptedReasoningModel(
        hypotheses=[_hyp("a")], evaluations=[_eval_tokens(0.4, 100)]
    )
    collector = fakes.RecordingDataCollector()

    report = _run(_request(token_budget=1500), model, collector)

    assert model.form_calls == 0
    assert collector.requested == []
    assert report.available is True
    assert report.confidence == 0.0
