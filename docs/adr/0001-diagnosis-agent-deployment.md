# ADR 0001: Diagnosis Agent deployment, identity, and A2A posture

Status: Proposed — pending human review

## Context

The Diagnosis Agent is the only LLM reasoning component in the Investigator and
the only one that calls a model API. Three decisions in this area are
architectural and are flagged here for explicit human review rather than being
settled silently in code.

## Decision

### 1. Private Cloud Run + authenticated A2A

The agent runs as a private Cloud Run service (internal ingress only). The
Orchestrator calls `POST /v1/diagnose` with a caller identity token; the agent
does not accept unauthenticated traffic. `/healthz` is the liveness probe.

### 2. Least-privilege identity (**needs human review**)

The service account holds only what the reasoning boundary needs:

- permission to call the Data Collector A2A endpoint (`DATA_COLLECTOR_URL`);
- `roles/pubsub.publisher` scoped to the diagnosis report and progress topics;
- read access to the model API key in Secret Manager.

It holds **no** operational MCP permissions and **no** Remediator permissions —
the agent never touches operational systems or actuates a fix. Only the
Remediator holds operational write permissions elsewhere in the system.

### 3. Model credentials from Secret Manager

The Claude model API key is read from Secret Manager at runtime, never committed,
baked into the image, or given a Terraform default. The exact model id is
deployment configuration (`DIAGNOSIS_MODEL`, default `claude-opus-4-8`).

## Consequences

- The identity role set above must be reviewed and approved before deployment.
- The wire contract stays the Orchestrator's minimal `DiagnosisReport`
  (`available`, `confidence`, `action`, `token_budget_used`); the rich report is
  published to analytics/report topics for audit, not returned on the wire.
- Broadening the evidence plane is transparent to this service: it always calls
  the Data Collector, which resolves unavailable sources to `source_unavailable`.
