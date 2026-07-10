"""The bounded diagnosis application entrypoint.

``diagnose`` runs a bounded hypothesis loop around the reasoning model and the
Data Collector, assembles a rich internal report for audit and analytics, emits
progress and completion observability, and projects the outcome onto the
Orchestrator's minimal wire ``DiagnosisReport``. The loop is the LangGraph
reasoning path expressed as deterministic orchestration: form hypothesis ->
gather evidence -> evaluate -> continue only while confidence and iteration
budgets allow.
"""

import contextlib
import dataclasses

from diagnosis_agent import models, ports, safety

MAX_ITERATIONS = 5
CONFIDENCE_THRESHOLD = 0.80
EVIDENCE_TOKEN_FLOOR = 2_000
DEGRADED_NO_LLM = "DEGRADED_NO_LLM"


async def diagnose(
    request: models.DiagnosisRequest,
    model: ports.ReasoningModel,
    collector: ports.DataCollectorClient,
    sink: ports.DiagnosisSink | None = None,
) -> models.DiagnosisReport:
    """Diagnoses one Investigation and returns the minimal wire report."""
    # In degraded-no-LLM mode the agent does not reason with a model; it defers
    # to human escalation by reporting explicit unavailability.
    if request.operating_mode == DEGRADED_NO_LLM:
        return _unavailable(0)

    state = models.LoopState()
    steps: list[tuple[models.Hypothesis, models.Evaluation]] = []
    best: tuple[models.Hypothesis, models.Evaluation] | None = None

    # Last-resort discipline: test supplied cache hints before asking the model
    # to generate any novel hypothesis.
    hint_queue = [_cache_hypothesis(hint) for hint in request.cache_hints]

    try:
        while state.iterations < MAX_ITERATIONS:
            remaining = request.token_budget - state.tokens_used
            if remaining < EVIDENCE_TOKEN_FLOOR:
                break

            if hint_queue:
                hypothesis = hint_queue.pop(0)
            else:
                hypothesis = await model.form_hypothesis(request, state)
            await _emit(sink, request, "HYPOTHESIS_FORMED")
            await _emit(sink, request, "DATA_REQUESTED")
            evidence = await collector.collect(
                request.investigation_id, (hypothesis.evidence_request,)
            )
            await _emit(sink, request, "DATA_RECEIVED")
            evaluation = await model.evaluate(hypothesis, evidence)
            await _emit(sink, request, "HYPOTHESIS_EVALUATED")

            steps.append((hypothesis, evaluation))
            if best is None or evaluation.confidence > best[1].confidence:
                best = (hypothesis, evaluation)
            state = dataclasses.replace(
                state,
                iterations=state.iterations + 1,
                tokens_used=state.tokens_used + evaluation.tokens_used,
                best_confidence=best[1].confidence,
            )

            if evaluation.confidence >= CONFIDENCE_THRESHOLD:
                break
    except Exception:
        return _unavailable(state.tokens_used)

    rich = _build_rich(request, steps, best, state)
    await _emit(sink, request, "DIAGNOSIS_COMPLETE")
    await _emit_report(sink, rich)
    return _project(rich)


def _cache_hypothesis(
    hint: models.ResolutionCandidate,
) -> models.Hypothesis:
    """Builds a hypothesis that tests whether a cached resolution applies."""
    return models.Hypothesis(
        statement=(
            f"cached resolution {hint.resolution_id} matches this failure"
        ),
        evidence_request=models.EvidenceRequest(
            request_id=f"cache-{hint.resolution_id}",
            source="spanner",
            query_type="recent_failures",
            params={"fingerprint": hint.failure_fingerprint},
            priority="blocking",
        ),
    )


def _build_rich(
    request: models.DiagnosisRequest,
    steps: list[tuple[models.Hypothesis, models.Evaluation]],
    best: tuple[models.Hypothesis, models.Evaluation] | None,
    state: models.LoopState,
) -> models.RichDiagnosisReport:
    """Assembles the full internal report from the recorded loop steps."""
    evidence = tuple(
        models.EvidenceItem(
            request_id=hypothesis.evidence_request.request_id,
            source=hypothesis.evidence_request.source,
            supported_hypothesis=hypothesis.statement,
            verdict=evaluation.verdict,
        )
        for hypothesis, evaluation in steps
    )
    ruled_out = tuple(
        models.RuledOutHypothesis(statement=hypothesis.statement)
        for hypothesis, evaluation in steps
        if evaluation.verdict is models.Verdict.RULED_OUT
    )
    action = best[1].recommended_action if best else None
    # A failed action carried in negative_context must never be re-proposed.
    blocked = (
        action is not None and action.action_type in request.negative_context
    )
    auto_fixable = safety.is_auto_fixable(action) and not blocked
    return models.RichDiagnosisReport(
        investigation_id=request.investigation_id,
        root_cause=best[0].statement if best else "",
        confidence=best[1].confidence if best else 0.0,
        affected_services=tuple(
            dict.fromkeys(alert.service_name for alert in request.alerts)
        ),
        affected_alert_record_ids=tuple(
            alert.alert_record_id for alert in request.alerts
        ),
        evidence=evidence,
        ruled_out=ruled_out,
        recommended_action=action,
        auto_fixable=auto_fixable,
        tokens_consumed=state.tokens_used,
        hypothesis_iterations=state.iterations,
        novel_pattern=best[1].novel_pattern if best else False,
        novel_pattern_description=(
            best[1].novel_pattern_description if best else None
        ),
        split_recommended=best[1].split_recommended if best else False,
        proposed_alert_groups=(best[1].proposed_alert_groups if best else ()),
    )


def _project(rich: models.RichDiagnosisReport) -> models.DiagnosisReport:
    """Projects the rich report onto the Orchestrator's wire contract."""
    action = rich.recommended_action if rich.auto_fixable else None
    if rich.split_recommended:
        action = None
    return models.DiagnosisReport(
        available=True,
        confidence=rich.confidence,
        action=action,
        token_budget_used=rich.tokens_consumed,
    )


def _unavailable(tokens_used: int) -> models.DiagnosisReport:
    """Builds an explicit-unavailability report for the Orchestrator."""
    return models.DiagnosisReport(
        available=False,
        confidence=0.0,
        action=None,
        token_budget_used=tokens_used,
    )


async def _emit(
    sink: ports.DiagnosisSink | None,
    request: models.DiagnosisRequest,
    kind: str,
) -> None:
    """Emits a progress event; observability never affects the diagnosis."""
    if sink is None:
        return
    with contextlib.suppress(Exception):
        await sink.emit_progress(
            request.investigation_id, models.ProgressEvent(kind=kind)
        )


async def _emit_report(
    sink: ports.DiagnosisSink | None, rich: models.RichDiagnosisReport
) -> None:
    """Emits the rich report; observability never affects the diagnosis."""
    if sink is None:
        return
    with contextlib.suppress(Exception):
        await sink.emit_report(rich)
