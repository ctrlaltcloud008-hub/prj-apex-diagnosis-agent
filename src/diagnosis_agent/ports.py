"""Boundary protocols for the bounded diagnosis loop.

The two seams are the reasoning model and the Data Collector. Everything else in
the agent is deterministic orchestration around these ports.
"""

import typing

from diagnosis_agent import models


class ReasoningModel(typing.Protocol):
    """Produces schema-validated reasoning decisions for the loop."""

    async def form_hypothesis(
        self, request: models.DiagnosisRequest, prior: models.LoopState
    ) -> models.Hypothesis:
        """Forms the next hypothesis and the evidence that would test it."""
        ...

    async def evaluate(
        self,
        hypothesis: models.Hypothesis,
        evidence: tuple[models.EvidenceResult, ...],
    ) -> models.Evaluation:
        """Judges a hypothesis against gathered evidence."""
        ...


class DataCollectorClient(typing.Protocol):
    """Requests typed evidence from the Data Collector A2A service."""

    async def collect(
        self,
        investigation_id: str,
        requests: tuple[models.EvidenceRequest, ...],
    ) -> tuple[models.EvidenceResult, ...]:
        """Returns provenance-tagged evidence results for the requests."""
        ...


class DiagnosisSink(typing.Protocol):
    """Persists rich reports and emits progress and analytics observability."""

    async def emit_progress(
        self, investigation_id: str, event: models.ProgressEvent
    ) -> None:
        """Emits one observational progress event."""
        ...

    async def emit_report(self, report: models.RichDiagnosisReport) -> None:
        """Persists and events the completed rich report once."""
        ...
