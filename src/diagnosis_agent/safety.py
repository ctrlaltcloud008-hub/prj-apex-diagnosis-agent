"""Action-safety policy for projecting recommendations onto the wire.

Confidence never overrides action safety. A recommended action may be surfaced
to the Orchestrator only when it is on the automatic allowlist, intrinsically
safe (reversible and bounded), and supported by the Remediator.
"""

from diagnosis_agent import models

# The Remediator's automatic allowlist: intrinsically safe, reversible actions.
AUTOMATIC_ALLOWLIST: frozenset[str] = frozenset(
    {"restart_deployment", "scale_workers", "trigger_sweep"}
)


def is_auto_fixable(action: models.RemediationAction | None) -> bool:
    """Returns whether an action may be auto-applied without human review."""
    if action is None:
        return False
    return (
        action.action_type in AUTOMATIC_ALLOWLIST
        and action.intrinsically_safe
        and action.supported
    )
