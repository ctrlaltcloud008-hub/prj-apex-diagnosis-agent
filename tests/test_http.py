"""Behavior tests for the diagnose A2A HTTP endpoint."""

from fastapi import testclient

from diagnosis_agent import __main__ as main_module
from diagnosis_agent import models
from tests import fakes


def _overrides(model, collector) -> testclient.TestClient:
    """Returns a TestClient whose seams are the given fakes."""
    main_module.app.dependency_overrides[main_module.get_model] = lambda: model
    main_module.app.dependency_overrides[main_module.get_collector] = lambda: (
        collector
    )
    return testclient.TestClient(main_module.app)


def test_diagnose_endpoint_returns_minimal_wire_report() -> None:
    hypothesis = models.Hypothesis(
        statement="worker starved of Spanner sessions",
        evidence_request=models.EvidenceRequest(
            request_id="ev-1",
            source="spanner",
            query_type="stuck_videos",
            params={},
            priority="blocking",
        ),
    )
    evaluation = models.Evaluation(
        verdict=models.Verdict.CONFIRMED,
        confidence=0.9,
        recommended_action=models.RemediationAction(
            action_type="restart_deployment",
            parameters={"deployment": "transcode-worker"},
            intrinsically_safe=True,
            supported=True,
        ),
        tokens_used=800,
    )
    client = _overrides(
        fakes.ScriptedReasoningModel([hypothesis], [evaluation]),
        fakes.RecordingDataCollector(),
    )

    response = client.post(
        "/v1/diagnose",
        json={
            "investigation_id": "investigation-1",
            "alerts": [
                {
                    "alert_record_id": "alert-a",
                    "service_name": "transcode-worker",
                    "alert_name": "latency",
                    "condition_name": "slow",
                    "error_code": "DEADLINE_EXCEEDED",
                    "resource_type": "cloud_run_revision",
                }
            ],
            "enrichment": {"available": True},
            "cache_hints": [],
            "negative_context": [],
            "operating_mode": "FULL",
            "token_budget": 50000,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "available": True,
        "confidence": 0.9,
        "action": {
            "action_type": "restart_deployment",
            "parameters": {"deployment": "transcode-worker"},
            "intrinsically_safe": True,
            "supported": True,
        },
        "token_budget_used": 800,
    }

    main_module.app.dependency_overrides.clear()
