"""One-shot conveniences against the public service.

Each builds a ``NormAPI`` client, makes its one call and closes it again. For
more than a call or two, make a ``NormAPI`` (or an ``AsyncNormAPI``) once and
keep it: it keeps its connections open.
"""

from __future__ import annotations

from typing import Literal, Optional, Union

import httpx

from ._core import DEFAULT_BASE_URL, DEFAULT_TIMEOUT, Document, Timeout
from ._types import (
    CheckReport,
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
from .client import NormAPI

__all__ = [
    "explain_rule",
    "generate_invoice",
    "generate_invoice_pdf",
    "parse",
    "validate",
    "validate_report",
]


def validate(
    document: Document,
    *,
    document_name: Optional[str] = None,
    rules: Optional[Literal["france", "peppol"]] = None,
    pdf: Optional[Literal["check"]] = None,
    api_key: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    language: Optional[Language] = None,
    customer: Optional[str] = None,
    timeout: Timeout = DEFAULT_TIMEOUT,
    http_client: Optional[httpx.Client] = None,
) -> ValidationResult:
    """One-shot ``NormAPI.validate`` against the public service."""
    with NormAPI(
        api_key=api_key,
        base_url=base_url,
        language=language,
        customer=customer,
        timeout=timeout,
        http_client=http_client,
    ) as client:
        return client.validate(document, document_name=document_name, rules=rules, pdf=pdf)


def validate_report(
    document: Document,
    *,
    document_name: Optional[str] = None,
    rules: Optional[Literal["france", "peppol"]] = None,
    pdf: Optional[Literal["check"]] = None,
    api_key: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    language: Optional[Language] = None,
    customer: Optional[str] = None,
    timeout: Timeout = DEFAULT_TIMEOUT,
    http_client: Optional[httpx.Client] = None,
) -> CheckReport:
    """One-shot ``NormAPI.validate_report`` against the public service."""
    with NormAPI(
        api_key=api_key,
        base_url=base_url,
        language=language,
        customer=customer,
        timeout=timeout,
        http_client=http_client,
    ) as client:
        return client.validate_report(document, document_name=document_name, rules=rules, pdf=pdf)


def parse(
    document: Document,
    *,
    validate: bool = False,
    api_key: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    language: Optional[Language] = None,
    customer: Optional[str] = None,
    timeout: Timeout = DEFAULT_TIMEOUT,
    http_client: Optional[httpx.Client] = None,
) -> ParseResult:
    """One-shot ``NormAPI.parse`` against the public service."""
    with NormAPI(
        api_key=api_key,
        base_url=base_url,
        language=language,
        customer=customer,
        timeout=timeout,
        http_client=http_client,
    ) as client:
        return client.parse(document, validate=validate)


def explain_rule(
    code: str,
    *,
    rules: Optional[Literal["peppol"]] = None,
    api_key: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    language: Optional[Language] = None,
    timeout: Timeout = DEFAULT_TIMEOUT,
    http_client: Optional[httpx.Client] = None,
) -> Optional[RuleInfo]:
    """One-shot ``NormAPI.explain_rule`` against the public service."""
    with NormAPI(
        api_key=api_key,
        base_url=base_url,
        language=language,
        timeout=timeout,
        http_client=http_client,
    ) as client:
        return client.explain_rule(code, rules=rules)


def generate_invoice(
    invoice: Union[InvoiceInput, ParsedInvoiceData],
    *,
    syntax: Optional[Syntax] = None,
    profile: Optional[Profile] = None,
    pdf_language: Optional[PdfLanguage] = None,
    api_key: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    language: Optional[Language] = None,
    customer: Optional[str] = None,
    timeout: Timeout = DEFAULT_TIMEOUT,
    http_client: Optional[httpx.Client] = None,
) -> GeneratedInvoice:
    """One-shot ``NormAPI.generate_invoice`` against the public service."""
    with NormAPI(
        api_key=api_key,
        base_url=base_url,
        language=language,
        customer=customer,
        timeout=timeout,
        http_client=http_client,
    ) as client:
        return client.generate_invoice(
            invoice, syntax=syntax, profile=profile, pdf_language=pdf_language
        )


def generate_invoice_pdf(
    invoice: Union[InvoiceInput, ParsedInvoiceData],
    *,
    profile: Optional[Profile] = None,
    pdf_language: Optional[PdfLanguage] = None,
    letterhead: Optional[Literal["auto", "none"]] = None,
    api_key: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    language: Optional[Language] = None,
    customer: Optional[str] = None,
    timeout: Timeout = DEFAULT_TIMEOUT,
    http_client: Optional[httpx.Client] = None,
) -> GeneratedInvoicePdf:
    """One-shot ``NormAPI.generate_invoice_pdf`` against the public service."""
    with NormAPI(
        api_key=api_key,
        base_url=base_url,
        language=language,
        customer=customer,
        timeout=timeout,
        http_client=http_client,
    ) as client:
        return client.generate_invoice_pdf(
            invoice, profile=profile, pdf_language=pdf_language, letterhead=letterhead
        )
