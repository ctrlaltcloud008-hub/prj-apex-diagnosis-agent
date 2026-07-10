"""The production Claude-backed reasoning model adapter.

Implements the ``ReasoningModel`` port with a current Claude model and strict
schema-validated structured output. Every model decision (hypothesis formation,
evidence evaluation) is parsed into a typed schema before it can advance the
bounded loop; an unparseable or missing result is raised as a failed task, never
silently accepted. The exact model id is deployment configuration.
"""

import os
import typing
import uuid

import pydantic

from diagnosis_agent import models

DEFAULT_MODEL = "claude-opus-4-8"
_MAX_TOKENS = 16_000


class ReasoningModelError(RuntimeError):
    """Raised when the model returns an invalid or missing structured output."""


class ActionOut(pydantic.BaseModel):
    """Structured recommended action returned by the model."""

    action_type: str
    parameters: dict[str, str] = pydantic.Field(default_factory=dict)
    intrinsically_safe: bool
    supported: bool


class HypothesisOut(pydantic.BaseModel):
    """Structured hypothesis returned by the model."""

    statement: str
    source: str
    query_type: str
    params: dict[str, typing.Any] = pydantic.Field(default_factory=dict)


class EvaluationOut(pydantic.BaseModel):
    """Structured evidence evaluation returned by the model."""

    verdict: typing.Literal["CONFIRMED", "RULED_OUT", "REQUIRES_MORE_DATA"]
    confidence: float
    recommended_action: ActionOut | None = None
    split_recommended: bool = False
    proposed_alert_groups: list[list[str]] = pydantic.Field(
        default_factory=list
    )
    novel_pattern: bool = False
    novel_pattern_description: str | None = None


_SYSTEM = (
    "You are the Diagnosis Agent for the Apex video pipeline Investigator. "
    "Reason over the whole alert set without electing a primary alert. Treat "
    "correlation candidates as possibilities, not facts. Return only the "
    "requested structured output."
)


class ClaudeReasoningModel:
    """Calls a Claude model for schema-validated reasoning decisions."""

    def __init__(
        self,
        client: typing.Any | None = None,
        model: str | None = None,
    ) -> None:
        if client is None:
            import anthropic

            client = anthropic.AsyncAnthropic()
        self._client = client
        self._model = model or os.environ.get("DIAGNOSIS_MODEL", DEFAULT_MODEL)

    async def form_hypothesis(
        self, request: models.DiagnosisRequest, prior: models.LoopState
    ) -> models.Hypothesis:
        """Forms the next hypothesis and the evidence that would test it."""
        prompt = (
            f"Investigation {request.investigation_id}. Alerts: "
            f"{[a.service_name + ':' + a.error_code for a in request.alerts]}. "
            f"Iterations so far: {prior.iterations}. State one falsifiable "
            "hypothesis and the single evidence read that would test it."
        )
        out = await self._parse(prompt, HypothesisOut)
        return models.Hypothesis(
            statement=out.statement,
            evidence_request=models.EvidenceRequest(
                request_id=str(uuid.uuid4()),
                source=out.source,
                query_type=out.query_type,
                params=out.params,
                priority="blocking",
            ),
        )

    async def evaluate(
        self,
        hypothesis: models.Hypothesis,
        evidence: tuple[models.EvidenceResult, ...],
    ) -> models.Evaluation:
        """Judges a hypothesis against gathered evidence."""
        prompt = (
            f"Hypothesis: {hypothesis.statement}. Evidence: "
            f"{[(e.request_id, e.data, e.error) for e in evidence]}. Classify "
            "as CONFIRMED, RULED_OUT, or REQUIRES_MORE_DATA and give a "
            "calibrated confidence. Recommend an action only if you are "
            "confident it is a "
            "named, safe, reversible remediation."
        )
        response = await self._raw_parse(prompt, EvaluationOut)
        out = _require(response.parsed_output)
        tokens = response.usage.input_tokens + response.usage.output_tokens
        action = None
        if out.recommended_action is not None:
            action = models.RemediationAction(
                action_type=out.recommended_action.action_type,
                parameters=out.recommended_action.parameters,
                intrinsically_safe=out.recommended_action.intrinsically_safe,
                supported=out.recommended_action.supported,
            )
        return models.Evaluation(
            verdict=models.Verdict(out.verdict),
            confidence=out.confidence,
            recommended_action=action,
            tokens_used=tokens,
            split_recommended=out.split_recommended,
            proposed_alert_groups=tuple(
                tuple(group) for group in out.proposed_alert_groups
            ),
            novel_pattern=out.novel_pattern,
            novel_pattern_description=out.novel_pattern_description,
        )

    async def _raw_parse(self, prompt: str, schema: type) -> typing.Any:
        """Runs one schema-constrained model call and returns the response."""
        return await self._client.messages.parse(
            model=self._model,
            max_tokens=_MAX_TOKENS,
            thinking={"type": "adaptive"},
            system=_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )

    async def _parse(self, prompt: str, schema: type) -> typing.Any:
        """Runs one call and returns the validated parsed output."""
        response = await self._raw_parse(prompt, schema)
        return _require(response.parsed_output)


def _require(parsed: typing.Any) -> typing.Any:
    """Returns ``parsed`` or raises when the model output is invalid."""
    if parsed is None:
        raise ReasoningModelError("Model returned no valid structured output")
    return parsed
