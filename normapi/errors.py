"""The errors the client raises.

Each carries the fields of the service's RFC 9457 problem detail (the
``application/problem+json`` body) that the TypeScript client exposes, under
Python names: ``status``, ``detail``, and for the refinements ``retry_after_seconds``,
``customer``, ``used``, ``limit``, ``resets_at``, ``findings``, ``ruleset_version``
and ``fields``.

A network failure, a timeout or a cancelled task is not translated: the
``httpx`` exception comes through as it is.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import List, Optional, Tuple

from ._types import RefusedFinding

__all__ = [
    "CustomerQuotaExceededError",
    "InvoiceNotPermittedError",
    "NormapiError",
    "RateLimitError",
    "ValidatorBusyError",
]


class NormapiError(Exception):
    """The service rejected or could not process the request (4xx/5xx)."""

    status: int
    """The HTTP status."""
    detail: str
    """RFC 9457 problem detail from the response body, when one was sent; else ``""``."""
    message: str

    def __init__(self, message: str, status: int, detail: str) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.detail = detail
        self._init_args: Tuple[object, ...] = (message, status, detail)

    def __reduce__(self) -> Tuple[object, Tuple[object, ...]]:
        # The subclasses take other arguments than Exception remembers, so a
        # plain pickle (multiprocessing, task queues) could not rebuild them.
        return (type(self), self._init_args)


class RateLimitError(NormapiError):
    """429: this client is over its request budget. Wait and retry."""

    retry_after_seconds: int
    """Seconds to wait before retrying, from the ``Retry-After`` header (5 when absent)."""

    def __init__(self, detail: str, retry_after_seconds: int) -> None:
        super().__init__("rate limit exceeded", 429, detail)
        self.retry_after_seconds = retry_after_seconds
        self._init_args = (detail, retry_after_seconds)


class CustomerQuotaExceededError(NormapiError):
    """429 from generation: the customer reached the monthly ceiling set for it.

    The customer named in ``X-Normapi-Customer``. Not a rate limit, and
    deliberately not a ``RateLimitError``: waiting ``retry_after_seconds`` means
    waiting until the month turns. The account's other customers, and
    validation, carry on; raise the ceiling with ``set_customer_allowance`` to
    go on now.
    """

    customer: str
    used: int
    """Invoices the customer generated this month."""
    limit: int
    """The ceiling."""
    resets_at: Optional[datetime]
    """When the next month starts, from the problem's ``resetsAt``, as an aware
    ``datetime``; ``None`` if it was absent or not a date.
    """
    retry_after_seconds: int

    def __init__(
        self,
        detail: str,
        customer: str,
        used: int,
        limit: int,
        resets_at: Optional[datetime],
        retry_after_seconds: int,
    ) -> None:
        super().__init__("customer ceiling reached", 429, detail)
        self.customer = customer
        self.used = used
        self.limit = limit
        self.resets_at = resets_at
        self.retry_after_seconds = retry_after_seconds
        self._init_args = (detail, customer, used, limit, resets_at, retry_after_seconds)


class ValidatorBusyError(NormapiError):
    """503: every validation slot is busy. Retrying shortly is the fix."""

    retry_after_seconds: int

    def __init__(self, detail: str, retry_after_seconds: int) -> None:
        super().__init__("validator at capacity", 503, detail)
        self.retry_after_seconds = retry_after_seconds
        self._init_args = (detail, retry_after_seconds)


class InvoiceNotPermittedError(NormapiError):
    """422 from generation: the data describes an invoice the rule set does not permit.

    Not a bug and not a malformed request: each finding names the violated rule
    (e.g. BR-DE-16), exactly as the validation endpoint would report it, and the
    request fields it concerns.
    """

    findings: List[RefusedFinding]
    ruleset_version: str
    fields: List[str]
    """The fields to correct: those of the ERROR findings, each once, in the
    order the findings name them. A warning's fields are on the finding alone:
    a warning did not refuse the invoice.
    """

    def __init__(
        self, detail: str, findings: Sequence[RefusedFinding], ruleset_version: str
    ) -> None:
        super().__init__("invoice not permitted by the rule set", 422, detail)
        self.findings = list(findings)
        self.ruleset_version = ruleset_version
        # dict.fromkeys keeps the first occurrence of each, in order: the
        # insertion-ordered set the TypeScript client builds with `new Set`.
        self.fields = list(
            dict.fromkeys(
                name
                for finding in self.findings
                if finding["severity"] == "ERROR"
                for name in finding["fields"]
            )
        )
        self._init_args = (detail, self.findings, ruleset_version)
