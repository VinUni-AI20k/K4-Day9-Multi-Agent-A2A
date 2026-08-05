class VerificationError(RuntimeError):
    """Raised when the verifier rejects a draft submission output."""


class HandoffContractError(RuntimeError):
    """Raised when an agent returns a handoff for another case or run."""

