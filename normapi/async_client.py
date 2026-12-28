"""The asyncio client: ``AsyncNormAPI``."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import TracebackType
from typing import Literal, Optional, Set, Type, Union

import httpx

from ._core import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT,
    UNSET,
    CallTimeout,
    ClientCore,
    CustomerArg,
    Document,
    Request,
    Timeout,
)
from ._types import (
    CheckReport,
    CustomerAllowance,
    CustomerMonth,
    CustomerPage,
    GeneratedInvoice,
    GeneratedInvoicePdf,
    InvoiceInput,
    Language,
    ParsedInvoiceData,
    ParseResult,
    PdfLanguage,
    Profile,
    RuleInfo,
    Syntax,
    ValidationResult,
)

__all__ = ["AsyncNormAPI"]


class AsyncNormAPI:
    """The asyncio client for the NormAPI service: validate, generate and read e-invoices.

    The same methods, options and results as ``NormAPI``, awaited; ``customers``
    is an async iterator. Cancelling the task cancels the request, as an
    ``AbortSignal`` does in the TypeScript client.

    The response is verified at runtime before it is returned as typed data:
    this library never asserts a network payload into a type it has not checked.
    A payload of another shape is a ``NormapiError``, never a half-read result.

    There are no automatic retries and no ``Idempotency-Key``: a call is sent
    once, and a 429 or 503 is raised for you to wait out (the errors carry
    ``retry_after_seconds``), exactly as the TypeScript client does.

    Args:
        api_key: Your NormAPI key (``nk_live_...``), sent as a Bearer token.
            Generation needs one; validation and rule lookups work without it
            under anonymous limits, and with it under your key's.
        base_url: Defaults to the public service. Point at your own deployment
            to override.
        language: The language of the findings' explanations, sent as
            ``Accept-Language``. The service answers in English when none is
            given. The rule set's own ``text`` is never translated.
        customer: For software that invoices on behalf of its own customers:
            your reference for the customer, sent as ``X-Normapi-Customer`` with
            every validation, parse and generation of this client: one client
            per customer, or set it per call instead. 1-64 letters, digits and
            ``. _ : -``, starting with a letter or digit; your own id, never a
            name or an email address. The service counts each customer on its
            own and can hold it to a monthly ceiling; it ignores the header on
            calls without a key.
        timeout: Seconds for each phase of a call (``httpx.Timeout`` or
            ``None`` for none), when this client makes its own ``httpx`` client.
            The default is 60.
        http_client: Your own ``httpx.AsyncClient``, e.g. for proxies, transports or
            instrumentation. You close it (``await http_client.aclose()``); its own
            timeout applies unless a call passes ``timeout``.
    """

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        language: Optional[Language] = None,
        customer: Optional[str] = None,
        timeout: Timeout = DEFAULT_TIMEOUT,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._core = ClientCore(
            api_key=api_key, base_url=base_url, language=language, customer=customer
        )
        self._owns_http = http_client is None
        self._http = httpx.AsyncClient(timeout=timeout) if http_client is None else http_client

    async def aclose(self) -> None:
        """Close the connections this client opened; a client you passed in stays open."""
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncNormAPI:
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        await self.aclose()

    async def _send(self, request: Request) -> httpx.Response:
        return await self._http.request(request.method, request.url, **request.send_kwargs())

    async def explain_rule(
        self,
        code: str,
        *,
        rules: Optional[Literal["peppol"]] = None,
        timeout: CallTimeout = UNSET,
    ) -> Optional[RuleInfo]:
        """Explain one rule by its code.

        The same text a finding carries, for a code you already have: from a
        log, from another validator's report.

        The code is matched without regard to case; the result names it as the
        rule set spells it. Returns ``None`` when no rule by that code is
        explained: schema findings (``cvc-*``) never are.

        Args:
            rules: ``"peppol"`` for the texts written for OpenPeppol's rules, as
                a Peppol BIS verdict carries them. The codes the Peppol rules
                share with KoSIT's, such as PEPPOL-EN16931-R010, read
                differently there. A code only the Peppol texts explain, a German
                country rule like DE-R-015, is answered from them without it.
        """
        response = await self._send(self._core.explain_rule_request(code, rules, timeout))
        return self._core.read_explain_rule(response)

    async def validate(
        self,
        document: Document,
        *,
        document_name: Optional[str] = None,
        rules: Optional[Literal["france", "peppol"]] = None,
        pdf: Optional[Literal["check"]] = None,
        customer: CustomerArg = UNSET,
        timeout: CallTimeout = UNSET,
    ) -> ValidationResult:
        """Validate one invoice document.

        Accepts XRechnung XML (UBL or CII) as text or bytes, or a
        ZUGFeRD/Factur-X hybrid PDF as bytes: the service detects the kind from
        the content, never from a declared type.

        An invalid invoice is a *successful* call: the verdict is in
        ``result["acceptable"]``. Errors are raised only when the request itself
        could not be processed.

        Args:
            document_name: Filename echoed into the report; never interpreted.
            rules: ``"france"`` judges the document by FNFE's French rules
                instead of the German ones, and for a Factur-X PDF checks the PDF
                as well, as errors. The French rules are chosen, never guessed: a
                German invoice fails them at once. ``"peppol"`` judges it by
                OpenPeppol's rules for Peppol BIS Billing 3.0: a Peppol BIS
                document gets them without asking, any other document gets a note
                saying so, and no verdict. Left out, the rules the document
                declares judge it: the German ones, or OpenPeppol's for Peppol
                BIS. The service refuses any other word with a 400.
            pdf: ``"check"`` also examines a ZUGFeRD PDF as a file: PDF/A-3 and
                its XMP metadata. What it breaks comes back as warnings of the
                origins ``PDFA`` and ``NORMAPI``. Under ``rules="france"`` a PDF
                is always examined.
            customer: The customer this call is for, overriding the client's
                ``customer``; ``None`` sends none.
        """
        request = self._core.validate_request(
            document,
            document_name=document_name,
            rules=rules,
            pdf=pdf,
            customer=customer,
            timeout=timeout,
        )
        return self._core.read_validate(await self._send(request))

    async def validate_report(
        self,
        document: Document,
        *,
        document_name: Optional[str] = None,
        rules: Optional[Literal["france", "peppol"]] = None,
        pdf: Optional[Literal["check"]] = None,
        language: Optional[Language] = None,
        customer: CustomerArg = UNSET,
        timeout: CallTimeout = UNSET,
    ) -> CheckReport:
        """Validate one invoice document and get the result as a PDF for its sender.

        The report says which invoice it is, what is wrong and what a correct
        invoice says, in plain words, then the fix, the official rule text and
        the location of each point for the sender's software. In German, English
        or French.

        The same check as ``validate``, with the same documents and errors. Free
        and never counted. The service makes the report in memory and does not
        store it.

        Args:
            document_name: The file's name, printed in the report. Any script:
                it is sent percent-encoded.
            rules: As for ``validate``.
            pdf: As for ``validate``.
            language: The language of the report, for whoever will read it. The
                client's ``language`` when absent, and English without either.
            customer: The customer this call is for, overriding the client's
                ``customer``; ``None`` sends none.
        """
        request = self._core.validate_report_request(
            document,
            document_name=document_name,
            rules=rules,
            pdf=pdf,
            language=language,
            customer=customer,
            timeout=timeout,
        )
        return self._core.read_validate_report(await self._send(request))

    async def parse(
        self,
        document: Document,
        *,
        validate: bool = False,
        customer: CustomerArg = UNSET,
        timeout: CallTimeout = UNSET,
    ) -> ParseResult:
        """Read an incoming invoice into data.

        The same documents ``validate`` takes: XRechnung or any EN 16931 invoice
        as UBL or CII, a ZUGFeRD/Factur-X PDF, detected from the content. Free
        and never counted, like validation.

        A document with gaps is read as far as it goes: what it lacks is
        ``None``, and what cannot be read as its type is ``None`` and listed in
        ``notMapped``. Only a document that is no invoice at all raises: a 422
        whose ``detail`` says why (not well-formed, a DOCTYPE, the wrong root
        element, a PDF without one).

        Args:
            validate: Also run the KoSIT validation and return its verdict as
                ``validation``, exactly what ``validate`` would return. Off by
                default: reading an invoice does not need the rule set, and is
                much faster without it.
            customer: The customer this call is for, overriding the client's.
        """
        request = self._core.parse_request(
            document, validate=validate, customer=customer, timeout=timeout
        )
        return self._core.read_parse(await self._send(request))

    async def generate_invoice(
        self,
        invoice: Union[InvoiceInput, ParsedInvoiceData],
        *,
        syntax: Optional[Syntax] = None,
        profile: Optional[Profile] = None,
        pdf_language: Optional[PdfLanguage] = None,
        customer: CustomerArg = UNSET,
        timeout: CallTimeout = UNSET,
    ) -> GeneratedInvoice:
        """Generate a validated e-invoice from invoice data.

        An XRechnung (UBL) unless the options say otherwise.

        The server computes every total and validates the generated document
        against the official rule set before responding: a returned result
        carries XML that passed. Data the rules reject raises
        ``InvoiceNotPermittedError`` with the findings.

        A ``ParseResult["invoice"]`` may be sent as it came, changed or not: what
        generation requires and the document lacked comes back as a 400 that
        names the field.

        Args:
            syntax: Output syntax: ``"ubl"`` (default) or UN/CEFACT ``"cii"``.
            profile: ``"xrechnung"`` when absent.
            pdf_language: The language of a ZUGFeRD PDF's page; see
                ``generate_invoice_pdf``. UBL and CII have no page: the service
                ignores the option there and names it in ``ignoredFields``. Sent
                only when given.
            customer: The customer this call is for, overriding the client's;
                ``None`` sends none.
        """
        request = self._core.generate_invoice_request(
            invoice,
            syntax=syntax,
            profile=profile,
            pdf_language=pdf_language,
            customer=customer,
            timeout=timeout,
        )
        return self._core.read_generate_invoice(await self._send(request))

    async def generate_invoice_pdf(
        self,
        invoice: Union[InvoiceInput, ParsedInvoiceData],
        *,
        profile: Optional[Profile] = None,
        pdf_language: Optional[PdfLanguage] = None,
        letterhead: Optional[Literal["auto", "none"]] = None,
        customer: CustomerArg = UNSET,
        timeout: CallTimeout = UNSET,
    ) -> GeneratedInvoicePdf:
        """Generate a complete ZUGFeRD hybrid.

        A PDF/A-3 with a human-readable invoice page and the validated CII
        invoice embedded. Same guarantee as ``generate_invoice``: the embedded
        document passed the official rule set before the response existed.

        The page is printed on the account's letterhead when it has one,
        uploaded in the dashboard; ``letterhead="none"`` gives the standard
        layout, and the result's ``letterhead`` and ``letterheadSkipped`` say
        which it was and why.

        Args:
            profile: XRechnung when absent; ``"en16931"`` makes it a ZUGFeRD
                EN 16931 hybrid, and so does ``"france"``, with the page in
                French.
            pdf_language: The language of the page: its words, dates and
                numbers. French under ``profile="france"`` and German under
                every other profile when absent: the seller's country does not
                decide, so a French seller's XRechnung keeps its German page.
                ``"en"`` prints it in English, with dates as ``08 Dec 2026`` and
                amounts as ``1,234.56``. The language changes the words only: the
                French legal mentions of a ``france`` invoice stand in French on
                a German or English page too, with that page's labels around
                them. A value other than ``"de"``, ``"en"`` or ``"fr"`` is a 400
                naming ``pdfLanguage``. Sent only when given.
            letterhead: Whether the PDF is printed on your account's letterhead,
                uploaded in the dashboard at https://normapi.com/konto/briefkopf.
                ``"auto"`` (the service's default when absent) prints it there
                unless the call is for one of your customers, the letterhead
                names a seller and the invoice's seller is another, or the
                letterhead waits for confirmation in the dashboard or failed its
                re-check; ``"none"`` gives the standard layout. A letterhead is
                never named by its id. Sent only when given.
            customer: The customer this call is for, overriding the client's;
                ``None`` sends none.
        """
        request = self._core.generate_invoice_pdf_request(
            invoice,
            profile=profile,
            pdf_language=pdf_language,
            letterhead=letterhead,
            customer=customer,
            timeout=timeout,
        )
        return self._core.read_generate_invoice_pdf(await self._send(request))

    async def list_customers(
        self,
        *,
        month: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        timeout: CallTimeout = UNSET,
    ) -> CustomerPage:
        """The account's customers in a month, most invoices generated first.

        One page at a time: pass the page's ``nextCursor`` as ``cursor`` for the
        next. Needs a key that belongs to an account; a key bound to a customer
        sees that customer only. Not counted.

        Args:
            month: The calendar month, ``YYYY-MM``; the current one when absent.
            limit: Customers per page, 1-1000; the service's default is 100.
            cursor: The previous page's ``nextCursor``.
        """
        request = self._core.list_customers_request(
            month=month, limit=limit, cursor=cursor, timeout=timeout
        )
        return self._core.read_customer_page(await self._send(request))

    async def customers(
        self,
        *,
        month: Optional[str] = None,
        limit: Optional[int] = None,
        timeout: CallTimeout = UNSET,
    ) -> AsyncIterator[CustomerMonth]:
        """Every page of ``list_customers``, in order, for a month's billing run."""
        cursor: Optional[str] = None
        seen: Set[str] = set()
        while True:
            page = await self.list_customers(
                month=month, limit=limit, cursor=cursor, timeout=timeout
            )
            for customer in page["customers"]:
                yield customer
            cursor = page["nextCursor"]
            if cursor is None:
                return
            if cursor in seen:
                return
            seen.add(cursor)

    async def get_customer(
        self, customer: str, *, month: Optional[str] = None, timeout: CallTimeout = UNSET
    ) -> CustomerMonth:
        """One customer's month: zeros for a customer that has not called yet."""
        request = self._core.get_customer_request(customer, month=month, timeout=timeout)
        return self._core.read_customer_month(await self._send(request))

    async def set_customer_allowance(
        self, customer: str, monthly_invoices: int, *, timeout: CallTimeout = UNSET
    ) -> CustomerAllowance:
        """Set or replace the most invoices the customer may generate in a month.

        1 to 10,000,000, at once and for the whole calendar month. Past it,
        generation for that customer raises ``CustomerQuotaExceededError``.
        """
        request = self._core.set_customer_allowance_request(
            customer, monthly_invoices, timeout=timeout
        )
        return self._core.read_customer_allowance(await self._send(request))

    async def clear_customer_allowance(
        self, customer: str, *, timeout: CallTimeout = UNSET
    ) -> None:
        """Remove the customer's ceiling; succeeds whether there was one or not."""
        request = self._core.clear_customer_allowance_request(customer, timeout=timeout)
        self._core.read_customer_call(await self._send(request))
