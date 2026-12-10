class IdentityError(ValueError):
    """Invalid identity input or incompatible revision context."""


class SnapshotValidationError(IdentityError):
    """A snapshot failed JSON, integrity, history, or document validation."""


class IdentityDecisionError(IdentityError):
    """An explicit identity decision is stale, incompatible, or conflicting."""
