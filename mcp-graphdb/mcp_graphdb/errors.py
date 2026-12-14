"""Errors returned to the agent as tool errors. Messages never contain credentials or hostnames."""


class KGToolError(Exception):
    """Base class: str(exc) is the agent-facing message."""


class KGUnavailable(KGToolError):
    def __init__(self, detail: str = ""):
        super().__init__("The knowledge graph is unavailable right now. Try again later." + (f" ({detail})" if detail else ""))


class KGNoLongerAvailable(KGToolError):
    pass


class QueryRejected(KGToolError):
    pass


# Contract with the backend agent runner: a tool error starting with this marker means the query
# layer refused a write. The backend stops the answer and records the attempt.
WRITE_REFUSED_MARKER = "Write refused:"


class WriteRefused(QueryRejected):
    """A write was attempted (a SPARQL Update, or a request outside the read-only allowlist)."""

    def __init__(self, detail: str):
        super().__init__(f"{WRITE_REFUSED_MARKER} {detail}")


class QueryTimeout(KGToolError):
    def __init__(self, seconds: float):
        super().__init__(
            f"The query exceeded the {seconds:g}-second time limit and was cancelled. "
            "Narrow it (add more specific patterns or a LIMIT) and try again."
        )


class InvalidArgument(KGToolError):
    pass
