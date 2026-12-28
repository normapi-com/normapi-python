"""What the sync and the async client share: the requests and the reading of answers.

Neither client builds a request or reads a response itself. Each asks this
module for a ``Request``, sends it with its own ``httpx`` client, and hands the
``httpx.Response`` back to the reader. Everything the two could disagree about
therefore lives in one place, and only the sending differs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional, Tuple, Union, cast
from urllib.parse import quote, quote_plus

import httpx

from . import _verify
from ._types import (
    CheckReport,
    CustomerAllowance,
    CustomerMonth,
    CustomerPage,
    CustomerQuota,
    GeneratedInvoice,
    GeneratedInvoicePdf,
    GeneratedNextRelease,
    InvoiceInput,
    Language,
    ParsedInvoiceData,
    ParseResult,
    PdfLanguage,
    Profile,
    RefusedFinding,
    RuleInfo,
    Syntax,
    ValidationResult,
)
from .errors import (
    CustomerQuotaExceededError,
    InvoiceNotPermittedError,
    NormapiError,
    RateLimitError,
    ValidatorBusyError,
)

DEFAULT_BASE_URL = "https://api.normapi.de"
"""The public service. Point ``base_url`` at your own deployment to override."""

DEFAULT_TIMEOUT = 60.0
"""Seconds, for each phase of a call, when this package makes its own ``httpx`` client.

The TypeScript client sets no timeout at all and leaves it to an ``AbortSignal``.
httpx's own default of 5 seconds would cut a validation off that is merely slow,
and an unbounded wait is a poor default in blocking code, so this is neither.
"""


class Unset:
    """The type of ``UNSET``: "the caller did not say", as distinct from ``None``."""

    _instance: Optional[Unset] = None

    def __new__(cls) -> Unset:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "UNSET"

    def __bool__(self) -> bool:
        return False


UNSET = Unset()
"""Default of ``customer`` and ``timeout`` on a call: use the client's own.

``customer=None`` is something else: it sends no customer on that call, whatever
the client names.
"""

Document = Union[str, bytes, bytearray, memoryview]
"""An invoice document: XML as text or bytes, or a ZUGFeRD/Factur-X PDF as bytes."""

Timeout = Union[float, httpx.Timeout, None]
CallTimeout = Union[float, httpx.Timeout, None, Unset]
CustomerArg = Union[str, None, Unset]


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    headers: httpx.Headers
    content: Optional[bytes]
    timeout: CallTimeout

    def send_kwargs(self) -> Dict[str, Any]:
        """The arguments of ``httpx``'s ``request``; the timeout only when the call set one."""
        kwargs: Dict[str, Any] = {"headers": self.headers}
        if self.content is not None:
            kwargs["content"] = self.content
        if not isinstance(self.timeout, Unset):
            kwargs["timeout"] = self.timeout
        return kwargs


# ---------------------------------------------------------------------------
# Small encoders, written to the letter of the JavaScript ones they stand in for
# ---------------------------------------------------------------------------


def encode_uri_component(value: str) -> str:
    """``encodeURIComponent``: keeps ``A-Z a-z 0-9 - _ . ! ~ * ' ( )``."""
    return quote(value, safe="!~*'()")


def encode_query(pairs: List[Tuple[str, str]]) -> str:
    """``URLSearchParams.toString()``: spaces as ``+``, everything but ``* - . _`` escaped."""
    return "&".join(
        f"{quote_plus(key, safe='*').replace('~', '%7E')}="
        f"{quote_plus(value, safe='*').replace('~', '%7E')}"
        for key, value in pairs
    )


def check_query(rules: Optional[str], pdf: Optional[str]) -> str:
    """The query of a check: what a validation and its report are asked with alike."""
    given = [("rules", rules), ("pdf", pdf)]
    return with_query([(name, value) for name, value in given if value is not None])


def with_query(pairs: List[Tuple[str, str]]) -> str:
    return f"?{encode_query(pairs)}" if pairs else ""


def parse_int(value: str) -> Optional[int]:
    """``Number.parseInt(value, 10)``: the leading integer, ``None`` for ``NaN``."""
    match = re.match(r"\s*([+-]?\d+)", value)
    return int(match.group(1)) if match else None


_INSTANT = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})"
    r"(?:[Tt ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?)?"
    r"\s*(Z|z|[+-]\d{2}(?::?\d{2})?)?"
)


def parse_instant(value: str) -> Optional[datetime]:
    """An ISO 8601 date or date-time as an aware ``datetime``; ``None`` if it is neither.

    Java writes instants with up to nine fractional digits, which
    ``datetime.fromisoformat`` refuses before Python 3.11, so this reads them
    itself. A time with no offset is UTC, as the service's are.
    """
    match = _INSTANT.fullmatch(value.strip())
    if match is None:
        return None
    year, month, day, hour, minute, second, fraction, offset = match.groups()
    zone = timezone.utc
    if offset is not None and offset not in ("Z", "z"):
        sign = -1 if offset[0] == "-" else 1
        digits = offset[1:].replace(":", "")
        zone = timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:] or "0")))
    try:
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            int(((fraction or "") + "000000")[:6]),
            tzinfo=zone,
        )
    except ValueError:
        return None


def _json_default(value: object) -> str:
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{value} cannot be sent as an amount")
        return format(value, "f")
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def to_json(value: object) -> bytes:
    """``JSON.stringify``: compact, with the characters of the text as they are."""
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=_json_default
    ).encode("utf-8")


def to_body(document: Document) -> bytes:
    if isinstance(document, str):
        return document.encode("utf-8")
    return bytes(document)


# ---------------------------------------------------------------------------
# Reading answers
# ---------------------------------------------------------------------------


def json_or_none(response: httpx.Response) -> object:
    """The body as JSON, or ``None`` when it is none (an empty or foreign body)."""
    try:
        return cast(object, response.json())
    except ValueError:
        return None


def is_ok(response: httpx.Response) -> bool:
    return 200 <= response.status_code < 300


def _record(body: object) -> Optional[Dict[str, object]]:
    return cast(Dict[str, object], body) if isinstance(body, dict) else None


def problem_detail(body: object) -> str:
    record = _record(body)
    if record is not None:
        detail = record.get("detail")
        if isinstance(detail, str):
            return detail
    return ""


def retry_after_seconds(response: httpx.Response) -> int:
    header = response.headers.get("Retry-After")
    if header is None:
        return 5
    parsed = parse_int(header)
    return parsed if parsed is not None and parsed > 0 else 5


def error_for(response: httpx.Response, body: object) -> NormapiError:
    detail = problem_detail(body)
    retry_after = retry_after_seconds(response)
    status = response.status_code
    if status == 429 and _verify.customer_quota_problem(body):
        problem = cast(Dict[str, Any], body)
        resets_at = problem.get("resetsAt")
        return CustomerQuotaExceededError(
            detail,
            problem["customer"],
            problem["used"],
            problem["limit"],
            parse_instant(resets_at) if isinstance(resets_at, str) else None,
            retry_after,
        )
    if status == 429:
        return RateLimitError(detail, retry_after)
    if status == 503:
        return ValidatorBusyError(detail, retry_after)
    return NormapiError(
        detail if detail else f"request failed with status {status}", status, detail
    )


def generation_error_for(response: httpx.Response, body: object) -> NormapiError:
    """Generation adds one refinement: a 422 with findings names the violated rules."""
    record = _record(body)
    if (
        response.status_code == 422
        and record is not None
        and isinstance(record.get("findings"), list)
    ):
        findings: List[RefusedFinding] = []
        for candidate in cast(List[object], record["findings"]):
            parsed = _verify.verified_finding(candidate)
            if parsed is not None:
                fields = _verify.parse_fields(
                    candidate.get("fields") if isinstance(candidate, dict) else None
                )
                findings.append(cast(RefusedFinding, {**parsed, "fields": fields}))
        ruleset_version = record.get("rulesetVersion")
        return InvoiceNotPermittedError(
            problem_detail(body),
            findings,
            ruleset_version if isinstance(ruleset_version, str) else "",
        )
    return error_for(response, body)


def ignored_fields_of(response: httpx.Response) -> List[str]:
    """``X-Normapi-Ignored-Fields`` as a list.

    The service names at most 20 and then ``+N more``, which stays in the list as
    it came.
    """
    header = response.headers.get("X-Normapi-Ignored-Fields")
    return [] if header is None or header == "" else header.split(", ")


def letterhead_of(response: httpx.Response) -> Optional[str]:
    """``X-Normapi-Letterhead``: the letterhead's id, or ``None`` for ``none`` and no header.

    An account without a letterhead gets neither.
    """
    header = response.headers.get("X-Normapi-Letterhead")
    return None if header is None or header in ("", "none") else header


def next_release_of(response: httpx.Response) -> Optional[GeneratedNextRelease]:
    """``X-Normapi-Next-Ruleset`` and its ``-From``, ``-Acceptable`` and ``-Findings``.

    Present on a Peppol BIS document while a release is pending. All three of
    the first are needed, with ``-Acceptable`` exactly ``true`` or ``false``:
    anything less is no next release, and the document is returned as ever.
    """
    ruleset_version = response.headers.get("X-Normapi-Next-Ruleset")
    mandatory_from = response.headers.get("X-Normapi-Next-Ruleset-From")
    acceptable = response.headers.get("X-Normapi-Next-Ruleset-Acceptable")
    if not ruleset_version or not mandatory_from or acceptable not in ("true", "false"):
        return None
    findings = response.headers.get("X-Normapi-Next-Ruleset-Findings", "")
    return {
        "rulesetVersion": ruleset_version,
        "mandatoryFrom": mandatory_from,
        "acceptable": acceptable == "true",
        "findingCodes": [code.strip() for code in findings.split(",") if code.strip() != ""],
    }


def customer_quota_of(response: httpx.Response) -> Optional[CustomerQuota]:
    """``X-Normapi-Customer-Used`` and ``-Limit``, present for a customer with a ceiling."""
    used = parse_int(response.headers.get("X-Normapi-Customer-Used", ""))
    limit = parse_int(response.headers.get("X-Normapi-Customer-Limit", ""))
    return {"used": used, "limit": limit} if used is not None and limit is not None else None


# ---------------------------------------------------------------------------
# The core itself
# ---------------------------------------------------------------------------


class ClientCore:
    """The configuration of a client, with the requests it makes and the answers it reads."""

    def __init__(
        self,
        *,
        api_key: Optional[str],
        base_url: str,
        language: Optional[Language],
        customer: Optional[str],
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.language = language
        self.api_key = api_key
        self.customer = customer

    def headers(
        self, content_type: Optional[str] = None, customer: CustomerArg = UNSET
    ) -> Dict[str, str]:
        """Request headers, with the explanation language and key when configured.

        And the customer: the call's own, else the client's; ``None`` sends none.
        """
        headers: Dict[str, str] = {}
        if content_type is not None:
            headers["Content-Type"] = content_type
        named = self.customer if isinstance(customer, Unset) else customer
        if named is not None and named != "":
            headers["X-Normapi-Customer"] = named
        if self.language is not None:
            headers["Accept-Language"] = self.language
        if self.api_key is not None and self.api_key != "":
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        headers: Dict[str, str],
        timeout: CallTimeout,
        content: Optional[bytes] = None,
    ) -> Request:
        # Latin-1, as a fetch header is: httpx's own default is ASCII, which
        # would refuse a document name such as "Rechnung für März.xml".
        return Request(
            method=method,
            url=f"{self.base_url}{path}",
            headers=httpx.Headers(headers, encoding="latin-1"),
            content=content,
            timeout=timeout,
        )

    # -- explain_rule -------------------------------------------------------

    def explain_rule_request(
        self, code: str, rules: Optional[Literal["peppol"]], timeout: CallTimeout
    ) -> Request:
        query = "" if rules is None else f"?rules={rules}"
        return self._request(
            "GET",
            f"/v1/rules/{encode_uri_component(code.strip())}{query}",
            self.headers(),
            timeout,
        )

    def read_explain_rule(self, response: httpx.Response) -> Optional[RuleInfo]:
        body = json_or_none(response)
        if response.status_code == 404:
            return None
        if not is_ok(response):
            raise error_for(response, body)
        info = _verify.verified_rule_info(body)
        if info is None:
            raise NormapiError(
                "unexpected response shape from the rules service", response.status_code, ""
            )
        return info

    # -- validate -----------------------------------------------------------

    def validate_request(
        self,
        document: Document,
        *,
        document_name: Optional[str],
        rules: Optional[str],
        pdf: Optional[str],
        customer: CustomerArg,
        timeout: CallTimeout,
    ) -> Request:
        headers = self.headers("application/xml", customer)
        if document_name is not None:
            headers["X-Document-Name"] = document_name
        search = check_query(rules, pdf)
        return self._request("POST", f"/v1/validate{search}", headers, timeout, to_body(document))

    def read_validate(self, response: httpx.Response) -> ValidationResult:
        body = json_or_none(response)
        if not is_ok(response):
            raise error_for(response, body)
        result = _verify.verified_validation_result(body)
        if result is None:
            raise NormapiError(
                "unexpected response shape from the validation service", response.status_code, ""
            )
        return result

    # -- validate_report ----------------------------------------------------

    def validate_report_request(
        self,
        document: Document,
        *,
        document_name: Optional[str],
        rules: Optional[str],
        pdf: Optional[str],
        language: Optional[Language],
        customer: CustomerArg,
        timeout: CallTimeout,
    ) -> Request:
        headers = self.headers("application/xml", customer)
        if document_name is not None:
            # Half a surrogate pair cannot be encoded, and one must not cost the report.
            printable = re.sub("[\ud800-\udfff]", "_", document_name)
            headers["X-Document-Name"] = encode_uri_component(printable)
        if language is not None:
            headers["Accept-Language"] = language
        return self._request(
            "POST",
            f"/v1/validate/report{check_query(rules, pdf)}",
            headers,
            timeout,
            to_body(document),
        )

    def read_validate_report(self, response: httpx.Response) -> CheckReport:
        if not is_ok(response):
            raise error_for(response, json_or_none(response))
        verdict = response.headers.get("X-Normapi-Acceptable")
        content_type = response.headers.get("Content-Type", "")
        if not content_type.startswith("application/pdf") or verdict not in (
            "true",
            "false",
            "unchecked",
        ):
            raise NormapiError(
                "unexpected response shape from the report service", response.status_code, ""
            )
        return {
            "pdf": bytes(response.content),
            "acceptable": None if verdict == "unchecked" else verdict == "true",
            "rulesetVersion": response.headers.get("X-Normapi-Ruleset"),
        }

    # -- parse --------------------------------------------------------------

    def parse_request(
        self,
        document: Document,
        *,
        validate: bool,
        customer: CustomerArg,
        timeout: CallTimeout,
    ) -> Request:
        search = "?validate=true" if validate is True else ""
        return self._request(
            "POST",
            f"/v1/parse{search}",
            self.headers("application/xml", customer),
            timeout,
            to_body(document),
        )

    def read_parse(self, response: httpx.Response) -> ParseResult:
        body = json_or_none(response)
        if not is_ok(response):
            raise error_for(response, body)
        result = _verify.verified_parse_result(body)
        if result is None:
            raise NormapiError(
                "unexpected response shape from the parse service", response.status_code, ""
            )
        return result

    # -- generate -----------------------------------------------------------

    def generate_invoice_request(
        self,
        invoice: Union[InvoiceInput, ParsedInvoiceData],
        *,
        syntax: Optional[Syntax],
        profile: Optional[Profile],
        pdf_language: Optional[PdfLanguage],
        customer: CustomerArg,
        timeout: CallTimeout,
    ) -> Request:
        query: List[Tuple[str, str]] = []
        if syntax is not None:
            query.append(("syntax", syntax))
        if profile is not None:
            query.append(("profile", profile))
        if pdf_language is not None:
            query.append(("pdfLanguage", pdf_language))
        return self._request(
            "POST",
            f"/v1/invoices{with_query(query)}",
            self.headers("application/json", customer),
            timeout,
            to_json(invoice),
        )

    def read_generate_invoice(self, response: httpx.Response) -> GeneratedInvoice:
        if not is_ok(response):
            raise generation_error_for(response, json_or_none(response))
        headers = response.headers
        return {
            # fetch's response.text(): always UTF-8, and a byte order mark is dropped
            "xml": response.content.decode("utf-8-sig", errors="replace"),
            "rulesetVersion": headers.get("X-Normapi-Ruleset"),
            "scenario": headers.get("X-Normapi-Scenario"),
            "ignoredFields": ignored_fields_of(response),
            "customer": headers.get("X-Normapi-Customer"),
            "customerQuota": customer_quota_of(response),
            "nextRelease": next_release_of(response),
        }

    def generate_invoice_pdf_request(
        self,
        invoice: Union[InvoiceInput, ParsedInvoiceData],
        *,
        profile: Optional[Profile],
        pdf_language: Optional[PdfLanguage],
        letterhead: Optional[str],
        customer: CustomerArg,
        timeout: CallTimeout,
    ) -> Request:
        query: List[Tuple[str, str]] = [("syntax", "zugferd")]
        if profile is not None:
            query.append(("profile", profile))
        if letterhead is not None:
            query.append(("letterhead", letterhead))
        if pdf_language is not None:
            query.append(("pdfLanguage", pdf_language))
        return self._request(
            "POST",
            f"/v1/invoices{with_query(query)}",
            self.headers("application/json", customer),
            timeout,
            to_json(invoice),
        )

    def read_generate_invoice_pdf(self, response: httpx.Response) -> GeneratedInvoicePdf:
        if not is_ok(response):
            raise generation_error_for(response, json_or_none(response))
        headers = response.headers
        return {
            "pdf": bytes(response.content),
            "rulesetVersion": headers.get("X-Normapi-Ruleset"),
            "scenario": headers.get("X-Normapi-Scenario"),
            "ignoredFields": ignored_fields_of(response),
            "letterhead": letterhead_of(response),
            "letterheadSkipped": headers.get("X-Normapi-Letterhead-Skipped"),
            "customer": headers.get("X-Normapi-Customer"),
            "customerQuota": customer_quota_of(response),
        }

    # -- customers ----------------------------------------------------------

    def _customer_request(
        self,
        path: str,
        method: str,
        timeout: CallTimeout,
        json_body: Optional[Dict[str, object]] = None,
    ) -> Request:
        """A call to ``/v1/customers``.

        Without ``X-Normapi-Customer``, whatever the client names: the path says
        which customer, and the header would count the call for one.
        """
        return self._request(
            method,
            path,
            self.headers(None if json_body is None else "application/json", None),
            timeout,
            None if json_body is None else to_json(json_body),
        )

    def read_customer_call(self, response: httpx.Response) -> object:
        if response.status_code == 204:
            return None
        body = json_or_none(response)
        if not is_ok(response):
            raise error_for(response, body)
        return body

    def list_customers_request(
        self,
        *,
        month: Optional[str],
        limit: Optional[int],
        cursor: Optional[str],
        timeout: CallTimeout,
    ) -> Request:
        query: List[Tuple[str, str]] = []
        if month is not None:
            query.append(("month", month))
        if limit is not None:
            query.append(("limit", str(limit)))
        if cursor is not None:
            query.append(("cursor", cursor))
        return self._customer_request(f"/v1/customers{with_query(query)}", "GET", timeout)

    def read_customer_page(self, response: httpx.Response) -> CustomerPage:
        page = _verify.verified_customer_page(self.read_customer_call(response))
        if page is None:
            raise NormapiError("unexpected response shape from the customers service", 200, "")
        return page

    def get_customer_request(
        self, customer: str, *, month: Optional[str], timeout: CallTimeout
    ) -> Request:
        search = with_query([] if month is None else [("month", month)])
        return self._customer_request(
            f"/v1/customers/{encode_uri_component(customer)}{search}", "GET", timeout
        )

    def read_customer_month(self, response: httpx.Response) -> CustomerMonth:
        month = _verify.verified_customer_month(self.read_customer_call(response))
        if month is None:
            raise NormapiError("unexpected response shape from the customers service", 200, "")
        return month

    def set_customer_allowance_request(
        self, customer: str, monthly_invoices: int, *, timeout: CallTimeout
    ) -> Request:
        return self._customer_request(
            f"/v1/customers/{encode_uri_component(customer)}/allowance",
            "PUT",
            timeout,
            {"monthlyInvoices": monthly_invoices},
        )

    def read_customer_allowance(self, response: httpx.Response) -> CustomerAllowance:
        allowance = _verify.verified_customer_allowance(self.read_customer_call(response))
        if allowance is None:
            raise NormapiError("unexpected response shape from the customers service", 200, "")
        return allowance

    def clear_customer_allowance_request(self, customer: str, *, timeout: CallTimeout) -> Request:
        return self._customer_request(
            f"/v1/customers/{encode_uri_component(customer)}/allowance", "DELETE", timeout
        )
