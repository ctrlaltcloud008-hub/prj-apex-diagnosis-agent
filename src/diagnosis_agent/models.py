"""Public domain types for bounded Investigation diagnosis.

The wire types (``DiagnosisRequest``, ``DiagnosisReport``, ``AlertRecord``,
``EnrichmentResult``, ``ResolutionCandidate``, ``RemediationAction``) mirror the
Orchestrator's ``DiagnosisAgentClient`` boundary exactly. The internal reasoning
types (``Hypothesis``, ``Evaluation``, ``LoopState``, ``EvidenceRequest``,
``EvidenceResult``) are execution-local and never leave the service on the wire.
"""

import dataclasses
import enum
import typing


@dataclasses.dataclass(frozen=True)
class AlertRecord:
    """One Alert Record linked to the Investigation under diagnosis."""

    alert_record_id: str
    service_name: str
    alert_name: str
    condition_name: str
    error_code: str
    resource_type: str


@dataclasses.dataclass(frozen=True)
class EnrichmentResult:
    """The KG Agent enrichment availability supplied by the Orchestrator."""

    available: bool


@dataclasses.dataclass(frozen=True)
class ResolutionCandidate:
    """A resolution-cache hint relevant to the Investigation."""

    resolution_id: str
    failure_fingerprint: str
    intrinsically_safe: bool
    success_rate: float
    applied_count: int
    status: str = "ACTIVE"
    scope: str = "INDEPENDENT"


@dataclasses.dataclass(frozen=True)
class RemediationAction:
    """A bounded operational action proposed for the Remediator."""

    action_type: str
    parameters: typing.Mapping[str, str]
    intrinsically_safe: bool
    supported: bool


@dataclasses.dataclass(frozen=True)
class DiagnosisRequest:
    """All evidence and limits supplied to the Diagnosis Agent."""

    investigation_id: str
    alerts: tuple[AlertRecord, ...]
    enrichment: EnrichmentResult | None
    cache_hints: tuple[ResolutionCandidate, ...]
    negative_context: tuple[str, ...]
    operating_mode: str
    token_budget: int


@dataclasses.dataclass(frozen=True)
class DiagnosisReport:
    """The minimal wire report the Orchestrator consumes."""

    available: bool
    confidence: float
    action: RemediationAction | None
    token_budget_used: int = 0


class Verdict(enum.StrEnum):
    """How an evidence result bears on the current hypothesis."""

    CONFIRMED = "CONFIRMED"
    RULED_OUT = "RULED_OUT"
    REQUIRES_MORE_DATA = "REQUIRES_MORE_DATA"


@dataclasses.dataclass(frozen=True)
class EvidenceRequest:
    """A typed evidence read the agent asks the Data Collector for."""

    request_id: str
    source: str
    query_type: str
    params: typing.Mapping[str, typing.Any]
    priority: str = "blocking"


@dataclasses.dataclass(frozen=True)
class EvidenceResult:
    """A provenance-tagged evidence result from the Data Collector."""

    request_id: str
    data: typing.Any
    error: typing.Any | None = None


@dataclasses.dataclass(frozen=True)
class Hypothesis:
    """One falsifiable hypothesis and the evidence that would test it."""

    statement: str
    evidence_request: EvidenceRequest


@dataclasses.dataclass(frozen=True)
class Evaluation:
    """The model's judgement of a hypothesis against gathered evidence."""

    verdict: Verdict
    confidence: float
    recommended_action: RemediationAction | None = None
    tokens_used: int = 0
    split_recommended: bool = False
    proposed_alert_groups: tuple[tuple[str, ...], ...] = ()
    novel_pattern: bool = False
    novel_pattern_description: str | None = None


@dataclasses.dataclass(frozen=True)
class LoopState:
    """Execution-local state carried across hypothesis iterations."""

    iterations: int = 0
    tokens_used: int = 0
    best_confidence: float = 0.0


@dataclasses.dataclass(frozen=True)
class EvidenceItem:
    """One link in the diagnosis evidence chain."""

    request_id: str
    source: str
    supported_hypothesis: str
    verdict: Verdict


@dataclasses.dataclass(frozen=True)
class RuledOutHypothesis:
    """A hypothesis the evidence rejected."""

    statement: str


@dataclasses.dataclass(frozen=True)
class RichDiagnosisReport:
    """The agent's full internal diagnosis, persisted for audit and analytics.

    The Orchestrator consumes only the lossy ``DiagnosisReport`` projection of
    this; the rich report preserves the reasoning for human review.
    """

    investigation_id: str
    root_cause: str
    confidence: float
    affected_services: tuple[str, ...]
    affected_alert_record_ids: tuple[str, ...]
    evidence: tuple[EvidenceItem, ...]
    ruled_out: tuple[RuledOutHypothesis, ...]
    recommended_action: RemediationAction | None
    auto_fixable: bool
    tokens_consumed: int
    hypothesis_iterations: int
    novel_pattern: bool = False
    novel_pattern_description: str | None = None
    split_recommended: bool = False
    proposed_alert_groups: tuple[tuple[str, ...], ...] = ()


@dataclasses.dataclass(frozen=True)
class ProgressEvent:
    """One observational progress signal from a running diagnosis."""

    kind: str
