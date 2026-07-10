"""Behavior tests for the real Claude-backed reasoning model adapter."""

import asyncio
import types

import pytest

from diagnosis_agent import models, reasoning


class _StubMessages:
    """A stub Anthropic messages resource returning scripted parse results."""

    def __init__(self, parsed, usage) -> None:
        self._parsed = parsed
        self._usage = usage
        self.calls: list[dict] = []

    async def parse(self, **kwargs):
        """Records the call and returns a scripted parse response."""
        self.calls.append(kwargs)
        return types.SimpleNamespace(
            parsed_output=self._parsed, usage=self._usage
        )


class _StubClient:
    """A stub Anthropic client exposing a scripted messages resource."""

    def __init__(self, parsed, usage) -> None:
        self.messages = _StubMessages(parsed, usage)


def _request() -> models.DiagnosisRequest:
    return models.DiagnosisRequest(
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


def test_evaluate_returns_typed_evaluation_with_real_token_usage() -> None:
    parsed = reasoning.EvaluationOut(
        verdict="CONFIRMED",
        confidence=0.9,
        recommended_action=reasoning.ActionOut(
            action_type="restart_deployment",
            parameters={"deployment": "transcode-worker"},
            intrinsically_safe=True,
            supported=True,
        ),
    )
    usage = types.SimpleNamespace(input_tokens=1000, output_tokens=200)
    model = reasoning.ClaudeReasoningModel(
        client=_StubClient(parsed, usage), model="claude-opus-4-8"
    )
    hypothesis = models.Hypothesis(
        statement="worker starved",
        evidence_request=models.EvidenceRequest(
            request_id="ev-1",
            source="spanner",
            query_type="stuck_videos",
            params={},
        ),
    )

    evaluation = asyncio.run(model.evaluate(hypothesis, ()))

    assert evaluation.verdict is models.Verdict.CONFIRMED
    assert evaluation.confidence == 0.9
    assert evaluation.tokens_used == 1200
    assert evaluation.recommended_action.action_type == "restart_deployment"


def test_invalid_model_output_is_a_failed_task() -> None:
    usage = types.SimpleNamespace(input_tokens=10, output_tokens=10)
    model = reasoning.ClaudeReasoningModel(
        client=_StubClient(None, usage), model="claude-opus-4-8"
    )
    hypothesis = models.Hypothesis(
        statement="x",
        evidence_request=models.EvidenceRequest(
            request_id="ev-1",
            source="logging",
            query_type="error_logs",
            params={},
        ),
    )

    with pytest.raises(reasoning.ReasoningModelError):
        asyncio.run(model.evaluate(hypothesis, ()))


def test_form_hypothesis_builds_typed_hypothesis() -> None:
    parsed = reasoning.HypothesisOut(
        statement="Spanner session pool exhausted",
        source="spanner",
        query_type="stuck_videos",
        params={"limit": 20},
    )
    usage = types.SimpleNamespace(input_tokens=500, output_tokens=100)
    model = reasoning.ClaudeReasoningModel(
        client=_StubClient(parsed, usage), model="claude-opus-4-8"
    )

    hypothesis = asyncio.run(
        model.form_hypothesis(_request(), models.LoopState())
    )

    assert hypothesis.statement == "Spanner session pool exhausted"
    assert hypothesis.evidence_request.source == "spanner"
    assert hypothesis.evidence_request.query_type == "stuck_videos"
