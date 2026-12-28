"""Runtime verification of the shape of a response.

Hand-rolled rather than pulled in as a dependency, like the TypeScript client's:
``httpx`` stays the only runtime dependency, and this library never asserts a
network payload into a type it has not checked. A payload that fails comes back
as ``None`` (or raises ``_Invalid`` inside a parser) and the caller turns it
into a ``NormapiError`` ("unexpected response shape from ...").

The checks are the TypeScript client's, one for one: what it refuses, this
refuses; what it reads leniently, this reads leniently.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Callable, Dict, List, Optional, cast
from urllib.parse import urlsplit

from ._types import (
    CustomerAllowance,
    CustomerMonth,
    CustomerPage,
    Explanation,
    Finding,
    NextRelease,
    ParseResult,
    Profile,
    RuleInfo,
    ValidationResult,
)

Guard = Callable[[object], bool]

_MISSING = object()
"""What a guard sees for a key the payload does not have."""


class _Invalid(Exception):
    """The payload is not of the shape the client can read."""


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------


def is_record(value: object) -> bool:
    return isinstance(value, dict)


def is_string(value: object) -> bool:
    return isinstance(value, str)


def is_boolean(value: object) -> bool:
    return isinstance(value, bool)


def is_finite_number(value: object) -> bool:
    """A JSON number: ``bool`` is no number here, nor is NaN or an infinity."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def is_integer(value: object) -> bool:
    """``Number.isInteger``: an integral JSON number, written ``3`` or ``3.0``."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and value.is_integer()


def nullable(guard: Guard) -> Guard:
    return lambda value: value is None or guard(value)


def list_of(guard: Guard) -> Guard:
    return lambda value: isinstance(value, list) and all(guard(item) for item in value)


def shape(
    fields: Mapping[str, Guard], optional_fields: Optional[Mapping[str, Guard]] = None
) -> Guard:
    """A record with every one of ``fields`` present and of its type.

    ``optional_fields`` may be absent but, once there, must be of their type.
    Fields the shape does not name stay as they came, so that a newer service
    that sends more still verifies.
    """
    optional = {} if optional_fields is None else dict(optional_fields)

    def guard(value: object) -> bool:
        if not isinstance(value, dict):
            return False
        for key, field_guard in fields.items():
            if not field_guard(value.get(key, _MISSING)):
                return False
        return all(field_guard(value[key]) for key, field_guard in optional.items() if key in value)

    return guard


text = nullable(is_string)
amount = nullable(is_finite_number)


def _string_or_null(value: object) -> Optional[str]:
    """Text or ``None``; a key the payload lacks (``_MISSING``) is another shape."""
    if value is None or isinstance(value, str):
        return value
    raise _Invalid


def _int_or_null(value: object) -> Optional[int]:
    if value is None:
        return None
    if is_integer(value) and isinstance(value, (int, float)):
        return int(value)
    raise _Invalid


def is_https_url(value: str) -> bool:
    """An absolute https URL: the link ends up in markup."""
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc != ""


# ---------------------------------------------------------------------------
# Findings, explanations, the validation result
# ---------------------------------------------------------------------------

_SEVERITIES = ("ERROR", "WARNING", "INFORMATION")
_ORIGINS = ("SCHEMA", "SCHEMATRON", "PDFA", "NORMAPI")


def parse_explanation(value: object) -> Optional[Explanation]:
    """Absent and ``None`` both mean "not explained".

    A deployment from before explanations existed simply does not send the
    field. Anything else must be a complete explanation whose link is an https
    page: it ends up in markup.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _Invalid
    meaning = value.get("meaning")
    cause = value.get("cause")
    fix = value.get("fix")
    url = value.get("url")
    if (
        not isinstance(meaning, str)
        or not isinstance(cause, str)
        or not isinstance(fix, str)
        or not isinstance(url, str)
        or not is_https_url(url)
    ):
        raise _Invalid
    explanation: Explanation = {"meaning": meaning, "cause": cause, "fix": fix, "url": url}
    problem = value.get("problem")
    if isinstance(problem, str):
        explanation["problem"] = problem
    correction = value.get("correction")
    if isinstance(correction, str):
        explanation["correction"] = correction
    return explanation


def parse_finding(value: object) -> Finding:
    if not isinstance(value, dict):
        raise _Invalid
    code = value.get("code")
    severity = value.get("severity")
    finding_text = value.get("text")
    origin = value.get("origin")
    if not isinstance(code, str) or not isinstance(finding_text, str):
        raise _Invalid
    if severity not in _SEVERITIES or origin not in _ORIGINS:
        raise _Invalid
    # Present, though null for the findings it does not apply to; only the rule
    # may be absent, as it is from every German result.
    location = _string_or_null(value.get("location", _MISSING))
    line = _int_or_null(value.get("line", _MISSING))
    column = _int_or_null(value.get("column", _MISSING))
    test = _string_or_null(value.get("test", _MISSING))
    rule = _string_or_null(value.get("rule"))
    explanation = parse_explanation(value.get("explanation"))
    finding = cast(
        Finding,
        {
            "code": code,
            "severity": severity,
            "text": finding_text,
            "origin": origin,
            "location": location,
            "line": line,
            "column": column,
            "test": test,
            "explanation": explanation,
        },
    )
    if rule is not None:
        finding["rule"] = rule
    # Words beside the finding, never part of it: anything but text is left out.
    in_this_invoice = value.get("inThisInvoice")
    if isinstance(in_this_invoice, str):
        finding["inThisInvoice"] = in_this_invoice
    return finding


def parse_fields(value: object) -> List[str]:
    """The names in a refused finding's ``fields``.

    Anything else names nothing rather than costing the finding: absent from a
    deployment before fields existed, and the rule it names is worth more than a
    malformed list.
    """
    if not isinstance(value, list):
        return []
    return [field for field in value if isinstance(field, str)]


def _is_rule_set(value: object) -> bool:
    return isinstance(value, str) and value != ""


def parse_validation_result(value: object) -> ValidationResult:
    if not isinstance(value, dict):
        raise _Invalid
    acceptable = value.get("acceptable")
    well_formed = value.get("wellFormed")
    schema_valid = value.get("schemaValid")
    schematron_valid = value.get("schematronValid")
    rules_evaluated = value.get("businessRulesEvaluated")
    ruleset_version = value.get("rulesetVersion")
    findings = value.get("findings")
    if (
        not isinstance(acceptable, bool)
        or not isinstance(well_formed, bool)
        or not isinstance(schema_valid, bool)
        or not isinstance(schematron_valid, bool)
        or not isinstance(rules_evaluated, bool)
        or not isinstance(ruleset_version, str)
        or not isinstance(findings, list)
    ):
        raise _Invalid
    scenario = _string_or_null(value.get("scenario", _MISSING))
    # The three fields of the French rules are absent from a German result, and
    # the service never sends them as null. A rule set's name is passed on
    # whatever it is (`suggestedRules` can arrive unasked, and a name this
    # version has not met must not cost the verdict), but it is a name: anything
    # but non-empty text, or a list of words, costs the result.
    rules = value.get("rules", _MISSING)
    suggested_rules = value.get("suggestedRules", _MISSING)
    not_checked = value.get("notChecked", _MISSING)
    if (
        (rules is not _MISSING and not _is_rule_set(rules))
        or (suggested_rules is not _MISSING and not _is_rule_set(suggested_rules))
        or (not_checked is not _MISSING and not list_of(is_string)(not_checked))
    ):
        raise _Invalid
    result = cast(
        ValidationResult,
        {
            "acceptable": acceptable,
            "wellFormed": well_formed,
            "schemaValid": schema_valid,
            "schematronValid": schematron_valid,
            "businessRulesEvaluated": rules_evaluated,
            "rulesetVersion": ruleset_version,
            "scenario": scenario,
            "findings": [parse_finding(finding) for finding in findings],
        },
    )
    if rules is not _MISSING:
        result["rules"] = cast(str, rules)
    if suggested_rules is not _MISSING:
        result["suggestedRules"] = cast(str, suggested_rules)
    if not_checked is not _MISSING:
        result["notChecked"] = list(cast(List[str], not_checked))
    next_release = _parse_next_release(value.get("nextRelease"))
    if next_release is not None:
        result["nextRelease"] = next_release
    return result


def _parse_next_release(value: object) -> Optional[NextRelease]:
    """The next OpenPeppol release's word, or ``None``.

    ``None`` for a result without one, and for one this version cannot read. It
    is advice beside the verdict, never part of it, so a shape this version does
    not know (a finding of a new origin, say) drops it and keeps the verdict:
    the whole-result refusal of the main fields is what made 0.9.0 throw away
    verdicts over one finding (spec 2026-12-18 section 5).
    """
    if not isinstance(value, dict):
        return None
    ruleset_version = value.get("rulesetVersion")
    mandatory_from = value.get("mandatoryFrom")
    acceptable = value.get("acceptable")
    findings = value.get("findings")
    if (
        not isinstance(ruleset_version, str)
        or not isinstance(mandatory_from, str)
        or not isinstance(acceptable, bool)
        or not isinstance(findings, list)
    ):
        return None
    try:
        parsed = [parse_finding(finding) for finding in findings]
    except _Invalid:
        return None
    return {
        "rulesetVersion": ruleset_version,
        "mandatoryFrom": mandatory_from,
        "acceptable": acceptable,
        "findings": parsed,
    }


def verified_validation_result(value: object) -> Optional[ValidationResult]:
    try:
        return parse_validation_result(value)
    except _Invalid:
        return None


def verified_finding(value: object) -> Optional[Finding]:
    try:
        return parse_finding(value)
    except _Invalid:
        return None


def verified_rule_info(value: object) -> Optional[RuleInfo]:
    """A rule explanation, or ``None`` when the payload is no such thing.

    The explanation is required here: a rule lookup that finds a rule and
    explains nothing is another shape.
    """
    if not isinstance(value, dict):
        return None
    code = value.get("code")
    language = value.get("language")
    if not isinstance(code, str) or language not in ("de", "en", "fr"):
        return None
    try:
        explanation = parse_explanation(value.get("explanation"))
    except _Invalid:
        return None
    if explanation is None:
        return None
    info = cast(RuleInfo, {"code": code, "language": language, "explanation": explanation})
    # Which texts answered is a note on the explanation, never a reason to lose it.
    rules = value.get("rules")
    if _is_rule_set(rules):
        info["rules"] = cast(str, rules)
    return info


# ---------------------------------------------------------------------------
# The parse result
#
# Its invoice is wide (some 150 fields), so it is checked by guards composed
# from a shape rather than written out field by field. A guard checks a payload
# and returns nothing of it: unknown fields stay as they came, so a newer
# service that sends more still verifies.
# ---------------------------------------------------------------------------

is_period = shape({"startDate": text, "endDate": text})

_ADDRESS_LINES: Dict[str, Guard] = {"line2": text, "line3": text, "countrySubdivision": text}

is_address = shape(
    {"street": text, "city": text, "postcode": text, "country": text}, _ADDRESS_LINES
)

is_identifier = shape({"id": is_string}, {"scheme": text})

is_party = shape(
    {
        "name": text,
        "identifier": text,
        "vatId": text,
        "taxNumber": text,
        "electronicAddress": text,
        "electronicAddressScheme": text,
        "address": nullable(is_address),
        "contact": nullable(shape({"name": text, "phone": text, "email": text})),
        "tradingName": text,
        "registrationId": text,
        "registrationIdScheme": text,
        "legalInformation": text,
    },
    {"identifierScheme": text, "additionalIdentifiers": nullable(list_of(is_identifier))},
)

# What France adds, and the general fields that came with it, are read
# leniently: the service may leave a part out, send it as null, or send a part
# or a value of a list this version has not met, and none of that may cost the
# result: the plan for this version is that a later API never breaks an
# installed client. So every part is optional and nullable, the values of the
# closed lists are plain text, and extra fields stay as they came. The one
# thing a part cannot be is of the wrong type: such a part is read as absent
# (see `tidy_invoice`, which runs before the strict guard of the rest).
is_lenient_address = shape(
    {}, {"street": text, "city": text, "postcode": text, "country": text, **_ADDRESS_LINES}
)

_FRANCE_PARTS: Dict[str, Guard] = {
    "recipient": text,
    "operation": text,
    "stage": text,
    "vatOnDebits": nullable(is_boolean),
    "vatFranchise": nullable(is_boolean),
    "discountTerms": text,
    "latePenalty": text,
    "recoveryFee": text,
    "serviceCode": text,
    "singleTaxablePerson": nullable(
        shape(
            {},
            {
                "memberId": text,
                "name": text,
                "vatId": text,
                "address": nullable(is_lenient_address),
            },
        )
    ),
    "billingAddress": nullable(is_lenient_address),
}

is_france = shape({}, _FRANCE_PARTS)

Tidy = Callable[[object], object]
"""What becomes of one field of a payload: itself, tidied, or ``_LEFT_OUT``."""

_LEFT_OUT = object()


def keeping(guard: Guard) -> Tidy:
    return lambda value: value if guard(value) else _LEFT_OUT


def tidy_record(fields: Mapping[str, Tidy]) -> Tidy:
    """A record tidied field by field, as ``fields`` say.

    A field they do not name, an unknown one included, stays as it came. A value
    that is no record is returned as it is.
    """

    def tidy(value: object) -> object:
        if not isinstance(value, dict):
            return value
        tidied_record: Dict[str, object] = {}
        for key, entry in value.items():
            field_tidy = fields.get(key)
            tidied = entry if field_tidy is None else field_tidy(entry)
            if tidied is not _LEFT_OUT:
                tidied_record[key] = tidied
        return tidied_record

    return tidy


def or_left_out(tidy: Tidy) -> Tidy:
    """Null or a record, tidied; anything else is left out."""
    return lambda value: tidy(value) if value is None or isinstance(value, dict) else _LEFT_OUT


def keeping_tidied(tidy: Tidy, guard: Guard) -> Tidy:
    """Tidied, then kept if the guard takes it, else left out."""

    def keep(value: object) -> object:
        tidied = tidy(value)
        return tidied if guard(tidied) else _LEFT_OUT

    return keep


def each_of(tidy: Tidy) -> Tidy:
    """Each entry of a list tidied; a value that is no list is returned as it is."""
    return lambda value: [tidy(entry) for entry in value] if isinstance(value, list) else value


def _keeping_each(guards: Mapping[str, Guard]) -> Tidy:
    return tidy_record({key: keeping(guard) for key, guard in guards.items()})


tidy_france = _keeping_each(_FRANCE_PARTS)

tidy_address = _keeping_each(_ADDRESS_LINES)

tidy_party = tidy_record(
    {
        "identifierScheme": keeping(text),
        "additionalIdentifiers": keeping(nullable(list_of(is_identifier))),
        "address": tidy_address,
    }
)

is_account = shape({"iban": is_string}, {"accountName": text, "bic": text})

is_payment = shape(
    {
        "meansCode": text,
        "iban": text,
        "reference": text,
        "meansText": text,
        "accountName": text,
        "bic": text,
        "card": nullable(shape({"number": text, "holder": text, "network": text})),
        "directDebit": nullable(
            shape({"mandateReference": text, "creditorId": text, "debitedAccount": text})
        ),
    },
    {"additionalAccounts": nullable(list_of(is_account))},
)

tidy_payment = tidy_record({"additionalAccounts": keeping(nullable(list_of(is_account)))})

is_note = shape({"text": is_string}, {"subjectCode": text})

is_payee = shape(
    {"name": is_string, "identifier": text, "registrationId": text},
    {"identifierScheme": text, "registrationIdScheme": text},
)

is_tax_representative = shape({"name": is_string, "vatId": is_string, "address": is_address})

is_attribute = shape({"name": is_string, "value": is_string})

is_classification = shape({"code": is_string, "scheme": is_string}, {"version": text})

_LINE_TERMS: Dict[str, Guard] = {
    "attributes": nullable(list_of(is_attribute)),
    "originCountry": text,
    "classifications": nullable(list_of(is_classification)),
    "netAmount": amount,
}

tidy_line = _keeping_each(_LINE_TERMS)

# The invoice of a parse answer, with the fields that came after the first
# release read as absent where they are of a type this version cannot read. The
# fields of the first release are left as they came, for the guard to refuse.
tidy_invoice = tidy_record(
    {
        "taxCurrency": keeping(text),
        "vatTotalInTaxCurrency": keeping(amount),
        "france": or_left_out(tidy_france),
        "seller": tidy_party,
        "buyer": tidy_party,
        "deliverTo": tidy_record({"address": tidy_address}),
        "payment": tidy_payment,
        "lines": each_of(tidy_line),
        "notes": keeping(nullable(list_of(is_note))),
        "salesOrderReference": keeping(text),
        "tenderReference": keeping(text),
        "invoicedObject": keeping(text),
        "invoicedObjectScheme": keeping(text),
        "buyerAccountingReference": keeping(text),
        "payee": keeping(nullable(is_payee)),
        "taxRepresentative": keeping_tidied(
            tidy_record({"address": tidy_address}), nullable(is_tax_representative)
        ),
    }
)

_LINE_ADJUSTMENT: Dict[str, Guard] = {
    "amount": amount,
    "percent": amount,
    "baseAmount": amount,
    "reason": text,
    "reasonCode": text,
}

is_line_allowance_charge = shape(_LINE_ADJUSTMENT)

is_allowance_charge = shape(
    {**_LINE_ADJUSTMENT, "vatCategory": text, "vatRate": amount, "vatExemptionReason": text}
)

is_line = shape(
    {
        "id": text,
        "name": text,
        "description": text,
        "quantity": amount,
        "unit": text,
        "unitPrice": amount,
        "vatCategory": text,
        "vatRate": amount,
        "vatExemptionReason": text,
        "allowances": list_of(is_line_allowance_charge),
        "charges": list_of(is_line_allowance_charge),
        "period": nullable(is_period),
        "orderLineReference": text,
        "note": text,
        "sellerItemId": text,
        "buyerItemId": text,
        "standardItemId": text,
        "standardItemIdScheme": text,
        "listPrice": amount,
        "baseQuantity": amount,
    },
    _LINE_TERMS,
)

is_invoice_data = shape(
    {
        "invoiceNumber": text,
        "issueDate": text,
        "typeCode": is_string,
        "precedingInvoices": list_of(shape({"number": text, "issueDate": text})),
        "dueDate": text,
        "deliveryDate": text,
        "deliverTo": nullable(
            shape(
                {
                    "name": text,
                    "locationId": text,
                    "locationIdScheme": text,
                    "address": nullable(is_address),
                }
            )
        ),
        "invoicePeriod": nullable(is_period),
        "currency": text,
        "buyerReference": text,
        "orderReference": text,
        "contractReference": text,
        "projectReference": text,
        "despatchAdviceReference": text,
        "attachments": list_of(
            shape(
                {
                    "id": text,
                    "description": text,
                    "filename": text,
                    "mimeCode": text,
                    "content": text,
                    "url": text,
                }
            )
        ),
        "note": text,
        "seller": nullable(is_party),
        "buyer": nullable(is_party),
        "payment": nullable(is_payment),
        "paymentTerms": text,
        "allowances": list_of(is_allowance_charge),
        "charges": list_of(is_allowance_charge),
        "prepaidAmount": amount,
        "lines": list_of(is_line),
    },
    {
        "taxCurrency": text,
        "vatTotalInTaxCurrency": amount,
        "france": nullable(is_france),
        "notes": nullable(list_of(is_note)),
        "salesOrderReference": text,
        "tenderReference": text,
        "invoicedObject": text,
        "invoicedObjectScheme": text,
        "buyerAccountingReference": text,
        "payee": nullable(is_payee),
        "taxRepresentative": nullable(is_tax_representative),
    },
)

_is_adjustments = list_of(shape({"amount": text}))

is_stated = shape(
    {
        "lineTotal": text,
        "allowanceTotal": text,
        "chargeTotal": text,
        "netTotal": text,
        "vatTotal": text,
        "vatAccountingCurrency": text,
        "vatTotalInAccountingCurrency": text,
        "grossTotal": text,
        "prepaidAmount": text,
        "roundingAmount": text,
        "amountDue": text,
        "vatBreakdown": list_of(
            shape(
                {
                    "category": text,
                    "rate": text,
                    "taxableAmount": text,
                    "vatAmount": text,
                    "exemptionReason": text,
                    "exemptionReasonCode": text,
                }
            )
        ),
        "lines": list_of(
            shape(
                {
                    "netAmount": text,
                    "priceDiscount": text,
                    "allowances": _is_adjustments,
                    "charges": _is_adjustments,
                }
            )
        ),
        "allowances": _is_adjustments,
        "charges": _is_adjustments,
    }
)

is_source = shape({"kind": lambda value: value in ("xml", "pdf"), "attachment": text})

is_not_mapped = list_of(shape({"path": is_string, "count": is_integer}))

_PROFILES = ("xrechnung", "en16931", "france", "peppol")


def _parse_profile(value: object) -> Optional[Profile]:
    """The profile a parse answer names: one this version knows, or ``None``.

    Which a profile the service names later also is, since ``profile`` is what
    to pass to generate and this version has nothing it could pass, and the rest
    of the answer is as good as ever. Anything else than text or ``None`` is
    another shape, which costs the answer.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise _Invalid
    return cast(Profile, value) if value in _PROFILES else None


def verified_parse_result(value: object) -> Optional[ParseResult]:
    try:
        return _parse_parse_result(value)
    except _Invalid:
        return None


def _parse_parse_result(value: object) -> ParseResult:
    if not isinstance(value, dict):
        raise _Invalid
    syntax = value.get("syntax")
    document_kind = value.get("documentKind")
    source = value.get("source")
    specification_id = value.get("specificationId", _MISSING)
    business_process = value.get("businessProcess", _MISSING)
    stated = value.get("stated")
    not_mapped = value.get("notMapped")
    invoice = tidy_invoice(value.get("invoice"))
    profile = _parse_profile(value.get("profile", _MISSING))
    if (
        syntax not in ("ubl", "cii")
        or document_kind not in ("invoice", "creditNote")
        or not text(specification_id)
        or not text(business_process)
        or not is_source(source)
        or not is_invoice_data(invoice)
        or not is_stated(stated)
        or not is_not_mapped(not_mapped)
    ):
        raise _Invalid
    # The verdict goes through the same parsing validate() applies, explanations
    # and all; absent is as good as null for a deployment that predates it.
    verdict = value.get("validation")
    validation = None if verdict is None else parse_validation_result(verdict)
    return cast(
        ParseResult,
        {
            "syntax": syntax,
            "documentKind": document_kind,
            "source": source,
            "specificationId": specification_id,
            "businessProcess": business_process,
            "profile": profile,
            "invoice": invoice,
            "stated": stated,
            "notMapped": not_mapped,
            "validation": validation,
        },
    )


# ---------------------------------------------------------------------------
# The customers' shapes
# ---------------------------------------------------------------------------


def _is_calls(value: object) -> bool:
    return isinstance(value, dict) and all(is_finite_number(count) for count in value.values())


is_customer_counts = shape(
    {"generated": is_finite_number, "refused": is_finite_number, "calls": _is_calls}
)

_is_customer_fields = shape({"customer": is_string, "monthlyInvoices": nullable(is_finite_number)})


def is_customer_month(value: object) -> bool:
    return is_customer_counts(value) and _is_customer_fields(value)


is_customer_page = shape(
    {
        "month": is_string,
        "customers": list_of(is_customer_month),
        "withoutCustomer": nullable(is_customer_counts),
        "nextCursor": text,
    }
)

is_customer_allowance = shape({"customer": is_string, "monthlyInvoices": is_finite_number})


def verified_customer_page(value: object) -> Optional[CustomerPage]:
    return cast(CustomerPage, value) if is_customer_page(value) else None


def verified_customer_month(value: object) -> Optional[CustomerMonth]:
    return cast(CustomerMonth, value) if is_customer_month(value) else None


def verified_customer_allowance(value: object) -> Optional[CustomerAllowance]:
    return cast(CustomerAllowance, value) if is_customer_allowance(value) else None


def customer_quota_problem(value: object) -> bool:
    """The problem a customer's ceiling is told by: its ``type`` and three fields."""
    return (
        isinstance(value, dict)
        and value.get("type") == "https://normapi.de/problems/customer-quota-exceeded"
        and isinstance(value.get("customer"), str)
        and is_finite_number(value.get("used"))
        and is_finite_number(value.get("limit"))
    )
