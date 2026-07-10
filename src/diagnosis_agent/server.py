"""Uvicorn entrypoint for the Diagnosis Agent Cloud Run service."""

import os


def main() -> None:
    """Serves the diagnose A2A app on the configured port."""
    import uvicorn

    uvicorn.run(
        "diagnosis_agent.__main__:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
    )
