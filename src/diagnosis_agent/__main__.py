"""A2A HTTP shell for the Diagnosis Agent."""

import os
import typing

import fastapi
import pydantic

from diagnosis_agent import diagnose as diagnose_module
from diagnosis_agent import models, ports


class AlertRecordBody(pydantic.BaseModel):
    """One Alert Record in a diagnose request."""

    alert_record_id: str
    service_name: str
    alert_name: str
    condition_name: str
    error_code: str
    resource_type: str


class EnrichmentBody(pydantic.BaseModel):
    """KG enrichment availability in a diagnose request."""

    available: bool


class ResolutionCandidateBody(pydantic.BaseModel):
    """A resolution-cache hint in a diagnose request."""

    resolution_id: str
    failure_fingerprint: str
    intrinsically_safe: bool
    success_rate: float
    applied_count: int
    status: str = "ACTIVE"
    scope: str = "INDEPENDENT"


class DiagnoseRequestBody(pydantic.BaseModel):
    """The diagnose A2A task submitted by the Orchestrator."""

    investigation_id: str
    alerts: list[AlertRecordBody]
    enrichment: EnrichmentBody | None = None
    cache_hints: list[ResolutionCandidateBody] = pydantic.Field(
        default_factory=list
    )
    negative_context: list[str] = pydantic.Field(default_factory=list)
    operating_mode: str
    token_budget: int


def _is_local() -> bool:
    """Returns whether hermetic adapters should be used."""
    return os.environ.get("ENV", "local") == "local"


def get_model() -> ports.ReasoningModel:
    """Returns the configured reasoning model."""
    from diagnosis_agent import reasoning

    return reasoning.ClaudeReasoningModel()


def get_collector() -> ports.DataCollectorClient:
    """Returns the configured Data Collector client."""
    from diagnosis_agent import gcp

    return gcp.DataCollectorHttpClient(
        base_url=_required_environment("DATA_COLLECTOR_URL")
    )


class _NullSink:
    """A diagnosis sink that drops observability, used for local runs."""

    async def emit_progress(
        self, investigation_id: str, event: models.ProgressEvent
    ) -> None:
        """Ignores the progress event."""

    async def emit_report(self, report: models.RichDiagnosisReport) -> None:
        """Ignores the rich report."""


def _required_environment(name: str) -> str:
    """Returns a required production configuration value."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def get_sink() -> ports.DiagnosisSink:
    """Returns the configured diagnosis observability sink."""
    if _is_local():
        return _NullSink()
    from diagnosis_agent import gcp

    return gcp.OtelPubSubDiagnosisSink(
        project_id=_required_environment("GCP_PROJECT_ID"),
        report_topic_id=_required_environment("DIAGNOSIS_REPORT_TOPIC_ID"),
        progress_topic_id=_required_environment("DIAGNOSIS_PROGRESS_TOPIC_ID"),
    )


app = fastapi.FastAPI()


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness probe for the Diagnosis Agent service."""
    return {"status": "ok"}


@app.post("/v1/diagnose")
async def diagnose_endpoint(
    body: DiagnoseRequestBody,
    model: typing.Annotated[ports.ReasoningModel, fastapi.Depends(get_model)],
    collector: typing.Annotated[
        ports.DataCollectorClient, fastapi.Depends(get_collector)
    ],
    sink: typing.Annotated[ports.DiagnosisSink, fastapi.Depends(get_sink)],
) -> dict[str, typing.Any]:
    """Diagnoses one Investigation and returns the minimal wire report."""
    request = _to_request(body)
    report = await diagnose_module.diagnose(
        request, model, collector, sink=sink
    )
    return _serialize(report)


def _to_request(body: DiagnoseRequestBody) -> models.DiagnosisRequest:
    """Maps the validated HTTP body to the domain request."""
    return models.DiagnosisRequest(
        investigation_id=body.investigation_id,
        alerts=tuple(
            models.AlertRecord(
                alert_record_id=alert.alert_record_id,
                service_name=alert.service_name,
                alert_name=alert.alert_name,
                condition_name=alert.condition_name,
                error_code=alert.error_code,
                resource_type=alert.resource_type,
            )
            for alert in body.alerts
        ),
        enrichment=(
            None
            if body.enrichment is None
            else models.EnrichmentResult(available=body.enrichment.available)
        ),
        cache_hints=tuple(
            models.ResolutionCandidate(
                resolution_id=hint.resolution_id,
                failure_fingerprint=hint.failure_fingerprint,
                intrinsically_safe=hint.intrinsically_safe,
                success_rate=hint.success_rate,
                applied_count=hint.applied_count,
                status=hint.status,
                scope=hint.scope,
            )
            for hint in body.cache_hints
        ),
        negative_context=tuple(body.negative_context),
        operating_mode=body.operating_mode,
        token_budget=body.token_budget,
    )


def _serialize(report: models.DiagnosisReport) -> dict[str, typing.Any]:
    """Renders a report as the Orchestrator's wire contract."""
    action = None
    if report.action is not None:
        action = {
            "action_type": report.action.action_type,
            "parameters": dict(report.action.parameters),
            "intrinsically_safe": report.action.intrinsically_safe,
            "supported": report.action.supported,
        }
    return {
        "available": report.available,
        "confidence": report.confidence,
        "action": action,
        "token_budget_used": report.token_budget_used,
    }
