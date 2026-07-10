"""Behavior tests for the Data Collector A2A client."""

import asyncio
import json

import httpx

from diagnosis_agent import gcp, models


def test_collect_maps_a2a_results_to_evidence_results() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(
            200,
            json={
                "investigation_id": "investigation-1",
                "results": [
                    {
                        "request_id": "ev-1",
                        "data": [{"msg": "boom"}],
                        "error": None,
                    },
                    {
                        "request_id": "ev-2",
                        "data": None,
                        "error": {
                            "code": "source_unavailable",
                            "retryable": True,
                        },
                    },
                ],
            },
        )

    client = gcp.DataCollectorHttpClient(
        "https://collector.internal",
        token_provider=lambda: "id-token",
        transport=httpx.MockTransport(handler),
    )
    requests = (
        models.EvidenceRequest(
            request_id="ev-1",
            source="logging",
            query_type="error_logs",
            params={"service": "worker"},
        ),
        models.EvidenceRequest(
            request_id="ev-2",
            source="gke",
            query_type="pods",
            params={},
        ),
    )

    results = asyncio.run(client.collect("investigation-1", requests))

    assert captured["body"]["task_type"] == "collect_data"
    assert captured["auth"] == "Bearer id-token"
    by_id = {r.request_id: r for r in results}
    assert by_id["ev-1"].data == [{"msg": "boom"}]
    assert by_id["ev-1"].error is None
    assert by_id["ev-2"].error["code"] == "source_unavailable"
