"""Real A2A adapters for the Diagnosis Agent boundaries.

``DataCollectorHttpClient`` is the agent's only evidence plane: it calls the
Data Collector's ``collect_data`` A2A endpoint and maps the provenance-tagged
results back to the agent's typed ``EvidenceResult``. The agent never talks
to operational MCPs or the Remediator directly.
"""

import typing

from diagnosis_agent import models


class DataCollectorHttpClient:
    """Requests typed evidence from the Data Collector over A2A."""

    def __init__(
        self,
        base_url: str,
        token_provider: typing.Callable[[], str] | None = None,
        transport: typing.Any | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token_provider = token_provider
        self._transport = transport

    async def collect(
        self,
        investigation_id: str,
        requests: tuple[models.EvidenceRequest, ...],
    ) -> tuple[models.EvidenceResult, ...]:
        """Posts a collect_data batch and returns typed evidence results."""
        import httpx

        payload = {
            "task_type": "collect_data",
            "investigation_id": investigation_id,
            "requests": [
                {
                    "request_id": request.request_id,
                    "source": request.source,
                    "query_type": request.query_type,
                    "params": dict(request.params),
                    "priority": request.priority,
                }
                for request in requests
            ],
        }
        headers = {}
        if self._token_provider is not None:
            headers["Authorization"] = f"Bearer {self._token_provider()}"
        async with httpx.AsyncClient(transport=self._transport) as client:
            response = await client.post(
                f"{self._base_url}/v1/collect_data",
                json=payload,
                headers=headers,
                timeout=60.0,
            )
            response.raise_for_status()
            body = response.json()
        return tuple(
            models.EvidenceResult(
                request_id=result["request_id"],
                data=result.get("data"),
                error=result.get("error"),
            )
            for result in body.get("results", [])
        )
