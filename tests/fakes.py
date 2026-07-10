"""Hermetic scripted fakes for driving the bounded diagnosis loop.

The reasoning model and the Data Collector are the two boundaries of the agent.
Injecting scripted fakes at these seams exercises the whole loop
deterministically with no model call and no network.
"""

from diagnosis_agent import models


class ScriptedReasoningModel:
    """A reasoning model that replays scripted hypotheses and evaluations."""

    def __init__(
        self,
        hypotheses: list[models.Hypothesis],
        evaluations: list[models.Evaluation],
    ) -> None:
        self._hypotheses = list(hypotheses)
        self._evaluations = list(evaluations)
        self.form_calls = 0
        self.evaluate_calls = 0

    async def form_hypothesis(
        self, request: models.DiagnosisRequest, prior: models.LoopState
    ) -> models.Hypothesis:
        """Returns the next scripted hypothesis."""
        hypothesis = self._hypotheses[self.form_calls]
        self.form_calls += 1
        return hypothesis

    async def evaluate(
        self,
        hypothesis: models.Hypothesis,
        evidence: tuple[models.EvidenceResult, ...],
    ) -> models.Evaluation:
        """Returns the next scripted evaluation."""
        evaluation = self._evaluations[self.evaluate_calls]
        self.evaluate_calls += 1
        return evaluation


class RecordingSink:
    """A diagnosis sink that captures rich reports and progress events."""

    def __init__(self, fail: bool = False) -> None:
        self._fail = fail
        self.reports: list[models.RichDiagnosisReport] = []
        self.progress: list[models.ProgressEvent] = []

    async def emit_progress(
        self, investigation_id: str, event: models.ProgressEvent
    ) -> None:
        """Records a progress event, optionally failing."""
        if self._fail:
            raise RuntimeError("sink down")
        self.progress.append(event)

    async def emit_report(self, report: models.RichDiagnosisReport) -> None:
        """Records a completed rich report, optionally failing."""
        if self._fail:
            raise RuntimeError("sink down")
        self.reports.append(report)


class FailingReasoningModel:
    """A reasoning model whose first decision raises a hard failure."""

    def __init__(self, error: Exception | None = None) -> None:
        self._error = error or RuntimeError("model unavailable")
        self.form_calls = 0

    async def form_hypothesis(
        self, request: models.DiagnosisRequest, prior: models.LoopState
    ) -> models.Hypothesis:
        """Raises to simulate a hard model failure."""
        self.form_calls += 1
        raise self._error

    async def evaluate(
        self,
        hypothesis: models.Hypothesis,
        evidence: tuple[models.EvidenceResult, ...],
    ) -> models.Evaluation:
        """Never reached; present to satisfy the port."""
        raise self._error


class RecordingDataCollector:
    """A Data Collector client that returns canned evidence, recording calls."""

    def __init__(
        self, results: dict[str, models.EvidenceResult] | None = None
    ) -> None:
        self._results = results or {}
        self.requested: list[models.EvidenceRequest] = []

    async def collect(
        self,
        investigation_id: str,
        requests: tuple[models.EvidenceRequest, ...],
    ) -> tuple[models.EvidenceResult, ...]:
        """Records requests and returns canned or empty results per request."""
        self.requested.extend(requests)
        return tuple(
            self._results.get(
                request.request_id,
                models.EvidenceResult(
                    request_id=request.request_id, data=None, error=None
                ),
            )
            for request in requests
        )
