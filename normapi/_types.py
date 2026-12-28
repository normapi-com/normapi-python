"""Request and response shapes of the NormAPI service, as ``TypedDict``\\s.

Each one mirrors a type of the TypeScript client (``@normapi/client``) one for
one, with the same keys in the same camelCase the JSON uses, so that a value
passes through the wire unchanged: what you send is the dict you built, and
what you get back is the dict the service sent (checked first, see
``normapi._verify``). Python names are used for the client, its methods and
their options; the data keeps the service's names.

A field that is optional in the TypeScript type is a key that may be absent
here (``total=False``). Where the TypeScript type says ``X | null``, the value
here is ``X`` or ``None``.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Dict, List, Literal, Optional, TypedDict, Union

# ---------------------------------------------------------------------------
# Words the service uses
# ---------------------------------------------------------------------------

Language = Literal["de", "en", "fr"]
"""The language of the explanations, sent as ``Accept-Language``."""

Profile = Literal["xrechnung", "en16931", "france", "peppol"]
"""The rules a generated invoice follows.

``xrechnung`` (the server's default) is the German CIUS public-sector buyers
require: it adds a buyer reference (BR-DE-15), a seller contact (BR-DE-2) and
both electronic addresses to EN 16931. ``en16931`` is the norm alone, which
section 14 UStG accepts between businesses; in a ZUGFeRD PDF it is the profile
EN 16931.

``france`` writes EN 16931 for a seller established in France, with what French
law adds to it (the cadre de facturation, the coded notes, the legal mentions),
taken from the ``france`` object of the invoice, which it requires. The invoice
is checked against FNFE's French rules (BR-FR) before it is returned, and a
mistake in the request that those rules would refuse is a 400 naming the field.
It declares the same specification as ``en16931``, so a ZUGFeRD PDF carries the
profile EN 16931 as well, with its page in French unless ``pdf_language`` says
otherwise.

``peppol`` writes Peppol BIS Billing 3.0, the format of the Peppol network, as
UBL only, checked against OpenPeppol's rules before it is returned. Both
electronic addresses need a scheme from Peppol's list of electronic address
schemes (EAS), such as ``0088`` for a GLN or ``9930`` for a German VAT number:
there is no ``EM`` (e-mail) default. ``syntax="cii"``, a PDF, a letterhead,
``pdf_language``, an electronic address without a scheme from that list
(PEPPOL-EN16931-CL008), and more than one document note unless seller and buyer
are both in Germany (PEPPOL-EN16931-R002) are each a 400 naming the field; what
else OpenPeppol's rules refuse is a 422, as under every profile. Until
22 February 2027 the document is also checked
against Peppol BIS Billing 3.1.0, which never refuses it and is reported in the
result's ``nextRelease``.
"""

PdfLanguage = Literal["de", "en", "fr"]
"""The language of the page of a ZUGFeRD PDF: its words, dates and numbers."""

RuleSet = Union[Literal["france", "peppol"], str]
"""A rule set the service names in a result: ``"france"`` or ``"peppol"`` today.

Typed so that an editor suggests them, and open so that a rule set the service
learns later reaches you as its name instead of costing you the whole result.
"""

Syntax = Literal["ubl", "cii"]
Severity = Literal["ERROR", "WARNING", "INFORMATION"]
Origin = Literal["SCHEMATRON", "SCHEMA", "PDFA", "NORMAPI"]
VatCategory = Literal["S", "Z", "E", "AE", "K", "G", "O", "L", "M"]

Amount = Union[int, float, str, Decimal]
"""A money field: a number, or text such as ``"199.00"`` — text never touches a float.

A ``Decimal`` is sent as the text of its value. That is the one thing this
client adds to the TypeScript types, which have no such type.
"""

FranceRecipient = Literal["business", "abroad", "consumer", "public"]
"""Who an invoice for France is for.

It decides the note BAR or ADN, which of the buyer's identifiers are required,
and the VAT categories possible. ``business``: a business in France (note
BAR = B2B), whose SIREN is required. ``abroad``: a business outside France
(BAR = B2BINT), with its own address and scheme; the only recipient for the
categories K and G. ``consumer``: a private person (BAR = B2C). ``public``: a
French public buyer (note ADN = B2G), whose SIREN and SIRET are required and to
whom Chorus Pro's limits apply.
"""

FranceOperation = Literal["goods", "services", "mixed"]
"""What is invoiced: the first letter of BT-23, the cadre de facturation.

``goods`` is B, ``services`` S, ``mixed`` M: goods and services that are not
incidental to one another (BR-FR-08).
"""

FranceStage = Literal["standard", "paid", "final"]
"""What kind of invoice it is in its life: the digit of BT-23.

``standard`` is 1; ``paid`` is 2, an invoice already paid, whose ``dueDate`` is
the payment date and whose BT-113 is the whole total (BR-FR-CO-09); ``final`` is
4, the invoice after a prepayment (BR-FR-CO-08).
"""

# ---------------------------------------------------------------------------
# What the validator returns
# ---------------------------------------------------------------------------


class _ExplanationRequired(TypedDict):
    meaning: str
    """What the rule actually requires, in ordinary language."""
    cause: str
    """Why an invoice typically trips it."""
    fix: str
    """What to change to make it pass."""
    url: str
    """The page with the full explanation and an XML example (always https)."""


class Explanation(_ExplanationRequired, total=False):
    """What a rule requires, why it typically fires, and how to fix it."""

    problem: str
    """What is wrong with the invoice, in one sentence without a rule code.

    For a reader who has never seen one: ``The amount due does not match the
    invoice's other totals.`` Left out by a deployment from before December 2026.
    """
    correction: str
    """What a correct invoice says instead, for the same reader."""


class _FindingRequired(TypedDict):
    code: str
    """Rule identifier, e.g. ``BR-CO-16``, or a ``cvc-*`` XML schema constraint."""
    severity: Severity
    text: str
    """The rule set's own explanation text (German for BR-DE rules)."""
    origin: Origin
    """What produced the finding.

    The XML schema, the Schematron rules, the PDF/A check of a Factur-X PDF
    under the French rules (``PDFA``), or a note from NormAPI itself that belongs
    to no rule set (``NORMAPI``): under the French rules, and under the Peppol
    rules (``NORMAPI-PEPPOL-PROFILE`` when they were asked for on a document they
    do not check, ``NORMAPI-PEPPOL-INCOMPLETE`` when they could not be applied
    in full).
    """
    location: Optional[str]
    """XPath of the offending node; ``None`` for schema findings."""
    line: Optional[int]
    """Line in the document; ``None`` for Schematron findings."""
    column: Optional[int]
    """Column in the document; ``None`` for Schematron findings."""
    test: Optional[str]
    """The assertion that failed.

    ``None`` for schema findings, and for every finding of the Peppol rules,
    whose rule files run on NormAPI's server only.
    """
    explanation: Optional[Explanation]
    """The rule in plain language, in the language the client asked for.

    Every business rule is explained; ``None`` means a schema finding, or a
    deployment from before explanations existed.
    """


class Finding(_FindingRequired, total=False):
    """One finding from the rule set: a violation, warning, or notice."""

    rule: str
    """The rule the finding belongs to.

    Sent under the French rules only, where FNFE writes one assert per rule and
    field, so ``code`` is ``BR-FR-05_BT-22-1`` and ``rule`` is ``BR-FR-05``, the
    code ``explain_rule`` takes. Absent from every other result, where the rule
    is the ``code``.
    """
    inThisInvoice: str
    """What this very invoice says, in the language asked for.

    ``This invoice says EUR 999.99; by calculation it is EUR 336.90.`` Left out
    where the service cannot name it for certain. It quotes the invoice, so
    treat it like one: it does not belong in a log.
    """


class CheckReport(TypedDict):
    """The check as a PDF: what ``validate_report`` returns."""

    pdf: bytes
    """The PDF. It holds the invoice's number, names and amounts."""
    acceptable: Optional[bool]
    """The verdict; ``None`` when no rules judged the document, or it is no readable XML."""
    rulesetVersion: Optional[str]
    """The rule set release that produced this verdict, e.g. ``v2026-08-31``."""


class RefusedFinding(Finding):
    """A finding of a refused generation, with the request fields it concerns.

    The caller sent data, not the XML that ``location`` points into.
    """

    fields: List[str]
    """Paths into the request, e.g. ``buyer.vatId`` or ``lines[1].unit``.

    Indices count from 0. A missing field is named too: a missing Leitweg-ID
    names ``buyerReference``. A rule about one field of every line keeps the
    position open, ``lines[].vatExemptionReason``. Empty when no field can be
    told, as for a rule on the computed totals, and from a deployment before
    fields existed.
    """


class _ValidationResultRequired(TypedDict):
    acceptable: bool
    """The verdict: the one flag to base an accept/reject decision on."""
    wellFormed: bool
    schemaValid: bool
    schematronValid: bool
    """Whether the business rules produced no findings at all.

    Not a verdict: informational advisories set this false on perfectly valid
    invoices.
    """
    businessRulesEvaluated: bool
    """False when a schema failure stopped the run early.

    An empty findings list then means "not checked", never "nothing wrong".
    """
    rulesetVersion: str
    """The rule set release that produced this verdict, e.g. ``v2026-01-31``."""
    scenario: Optional[str]
    """Which rule scenario judged the document.

    E.g. ``EN16931 XRechnung (UBL Invoice)`` or ``EN16931 (CII)``. ``None`` when
    no scenario matched, in which case nothing was checked and
    ``acceptable: False`` is a refusal to judge.
    """
    findings: List[Finding]


class NextRelease(TypedDict):
    """What the next OpenPeppol release says of a Peppol BIS document.

    Present while it is published but not yet mandatory: Peppol BIS Billing
    3.1.0 until 22 February 2027. It never changes the verdict.
    """

    rulesetVersion: str
    """The release, e.g. ``Peppol BIS Billing 3.1.0 (OpenPeppol, CEN 1.3.17)``."""
    mandatoryFrom: str
    """The day it starts judging, in UTC, e.g. ``2027-02-22``."""
    acceptable: bool
    """The verdict it would give."""
    findings: List[Finding]
    """Only its findings the result's own list lacks: what to fix before that day."""


class ValidationResult(_ValidationResultRequired, total=False):
    rules: RuleSet
    """``france`` when the French rules judged the document, ``peppol`` when
    OpenPeppol's did; left out otherwise.

    Asked for with ``rules="france"`` or ``rules="peppol"``, or chosen by the
    service: the French rules for an EXTENDED-CTC-FR invoice, the Peppol rules
    for a Peppol BIS Billing 3.0 document (its BT-24 names Peppol).
    """
    suggestedRules: RuleSet
    """``france`` when the document looks like a French invoice but was checked
    without the French rules: the verdict is the German rules', and checking
    again with ``rules="france"`` would judge it by France's. Left out otherwise.
    """
    notChecked: List[str]
    """What the result did not check, as fixed words. Left out when empty.

    A passing verdict does not cover these. Under the French rules, what no
    validator can check from the invoice alone: ``siren-status``,
    ``ppf-directory``, ``invoice-number-uniqueness``,
    ``rules-outside-schematron``, and ``chorus-pro`` for a public buyer.

    Under the Peppol rules: ``participant-registration`` (whether seller and
    buyer are registered in the Peppol network), ``peppol-envelope`` (the SBDH
    the invoice travels in) and ``receiver-rules`` (rules a receiver sets beyond
    Peppol BIS).

    A Peppol document NormAPI recognises but does not check by the Peppol rules
    is judged by the German ones, and its result carries one word saying why:
    ``peppol-self-billing`` (a Peppol Self-Billing document),
    ``peppol-envelope-upload`` (an SBDH envelope sent around the invoice) or
    ``peppol-in-pdf`` (a Peppol BIS document taken out of a PDF).
    """
    nextRelease: NextRelease
    """For a Peppol BIS document while the next OpenPeppol release is published
    but not yet mandatory: what it would say. Left out otherwise.
    """


class _RuleInfoRequired(TypedDict):
    code: str
    """The code as the rule set spells it, e.g. ``BR-DE-23-a``."""
    language: Language
    """The language the explanation is written in."""
    explanation: Explanation


class RuleInfo(_RuleInfoRequired, total=False):
    """One rule, explained: what ``explain_rule`` returns."""

    rules: RuleSet
    """``peppol`` when the texts written for OpenPeppol's rules answered; left out otherwise."""


# ---------------------------------------------------------------------------
# The invoice to generate
# ---------------------------------------------------------------------------


class _AddressInputRequired(TypedDict):
    country: str
    """BT-40 / BT-55 / BT-69 / BT-80, ISO 3166-1 alpha-2, e.g. ``DE``."""


class AddressInput(_AddressInputRequired, total=False):
    """A postal address: the seller's (BG-5), the buyer's (BG-8), the tax
    representative's (BG-12) or the delivery's (BG-15).

    EN 16931 requires only the country. XRechnung requires city and postcode on
    the seller and the buyer (BR-DE-3/4, BR-DE-8/9), and on a delivery address
    that is given (BR-DE-10/11); without them an XRechnung is a 422.
    """

    street: str
    """BT-35 / BT-50 / BT-64 / BT-75, the first address line."""
    line2: str
    """BT-36 / BT-51 / BT-65 / BT-76, a second line: a building, a floor."""
    line3: str
    """BT-162 / BT-163 / BT-164 / BT-165, a third line."""
    city: str
    """BT-37 / BT-52 / BT-66 / BT-77."""
    postcode: str
    """BT-38 / BT-53 / BT-67 / BT-78."""
    countrySubdivision: str
    """BT-39 / BT-54 / BT-68 / BT-79, a region or state, e.g. ``Bayern``."""


class ContactInput(TypedDict, total=False):
    name: str
    """BT-41."""
    phone: str
    """BT-42."""
    email: str
    """BT-43."""


class _PartyInputRequired(TypedDict):
    name: str
    """BT-27 / BT-44: the legal name."""
    address: AddressInput


class PartyInput(_PartyInputRequired, total=False):
    identifier: str
    """BT-29 / BT-46.

    Sellers without a VAT id need this for BR-CO-26; the tax number alone
    satisfies only BR-DE-16, and repeating it here is fine.
    """
    identifierScheme: str
    """BT-29-1 / BT-46-1, the ISO 6523 ICD of ``identifier``.

    ``"0009"`` for a French SIRET, ``"0160"`` for a GTIN. Under every profile it
    is written only when given, and it comes with an ``identifier``: alone it is
    a 400. With ``profile="france"`` an identifier needs its scheme
    (BR-FR-CO-10). The seller's ``"0231"`` is not given here: it comes from
    ``France.singleTaxablePerson``.
    """
    vatId: str
    """BT-31 / BT-48, e.g. ``DE123456789``."""
    taxNumber: str
    """BT-32: the German Steuernummer."""
    electronicAddress: str
    """BT-34 / BT-49, usually an email address. XRechnung requires both sides'."""
    electronicAddressScheme: str
    """EAS code for the electronic address; defaults to ``EM`` (email).

    Under ``profile="peppol"`` there is no default: a code from Peppol's list,
    such as ``0088`` for a GLN or ``9930`` for a German VAT number.
    """
    contact: ContactInput
    """BG-6. XRechnung requires it on the seller, all three parts (BR-DE-2 to 7)."""
    tradingName: str
    """BT-28 / BT-45, the name traded under beside the legal one."""
    registrationId: str
    """BT-30 / BT-47, the register entry: ``HRB 123456`` for a GmbH."""
    registrationIdScheme: str
    """BT-30-1 / BT-47-1, ISO 6523 ICD: none for German registers, ``0002`` for a SIREN."""
    legalInformation: str
    """BT-33, seller only: seat, register court and managing directors."""
    additionalIdentifiers: Sequence[IdentifierInput]
    """The seller's further identifiers, after ``identifier`` (BT-29 repeats); at
    most 10. The buyer has one (BT-46): on the buyer it is a 400.
    """


class _IdentifierInputRequired(TypedDict):
    id: str
    """BT-29."""


class IdentifierInput(_IdentifierInputRequired, total=False):
    """One more identifier of the seller (BT-29 repeats)."""

    scheme: str
    """BT-29-1, the ISO 6523 ICD of ``id``, e.g. ``"0088"`` for a GLN."""


class _CardInputRequired(TypedDict):
    number: str
    """BT-87: at most the first 6 and last 4 digits, without mask characters."""


class CardInput(_CardInputRequired, total=False):
    holder: str
    """BT-88."""
    network: str
    """VISA, MasterCard ...; UBL writes NA when absent."""


class DirectDebitInput(TypedDict, total=False):
    mandateReference: str
    """BT-89."""
    creditorId: str
    """BT-90, the SEPA creditor identifier."""
    debitedAccount: str
    """BT-91, the buyer IBAN debited."""


class _PaymentInputRequired(TypedDict):
    meansCode: str
    """BT-81, UNTDID 4461: ``"58"`` SEPA credit transfer, ``"30"`` credit
    transfer, ``"59"`` SEPA direct debit, ``"48"``/``"54"``/``"55"`` card,
    ``"10"`` cash.
    """


class PaymentInput(_PaymentInputRequired, total=False):
    meansText: str
    """BT-82, the means in words."""
    iban: str
    """BT-84: required by BR-DE-23-a for transfer codes."""
    accountName: str
    """BT-85, the payee account holder."""
    bic: str
    """BT-86."""
    reference: str
    """BT-83: remittance information."""
    card: CardInput
    """BG-18, with means 48, 54 or 55."""
    directDebit: DirectDebitInput
    """BG-19, with means 59; leave out the payee IBAN (BR-DE-25-b)."""
    additionalAccounts: Sequence[AccountInput]
    """Further payee accounts (BG-17), under the same ``meansCode``; at most 10.

    Each is written as payment means of its own, with the same code.
    """


class _AccountInputRequired(TypedDict):
    iban: str
    """BT-84."""


class AccountInput(_AccountInputRequired, total=False):
    """BG-17, one more account the payer may pay into."""

    accountName: str
    """BT-85."""
    bic: str
    """BT-86."""


class LineAllowanceChargeInput(TypedDict, total=False):
    """BG-27 / BG-28: changes the line net, in the line's VAT category."""

    amount: Amount
    percent: Amount
    baseAmount: Amount
    """What the percentage is taken of; only with ``percent`` (PEPPOL-EN16931-R042)."""
    reason: str
    reasonCode: str
    """UNTDID 5189 for an allowance (95 discount), UNTDID 7161 for a charge (FC freight)."""


class _AllowanceChargeInputRequired(TypedDict):
    vatCategory: VatCategory
    """BT-95 / BT-102, UNTDID 5305."""


class AllowanceChargeInput(_AllowanceChargeInputRequired, LineAllowanceChargeInput, total=False):
    """BG-20 / BG-21. Give amount or percent, exactly one; reason or reasonCode."""

    vatRate: Amount
    """BT-96 / BT-103, percent."""
    vatExemptionReason: str
    """BT-120, as on a line."""


class PeriodInput(TypedDict, total=False):
    """Either end may stand alone (BR-CO-19, BR-CO-20)."""

    startDate: str
    """BT-73 / BT-134, as YYYY-MM-DD."""
    endDate: str
    """BT-74 / BT-135, as YYYY-MM-DD."""


class _LineInputRequired(TypedDict):
    name: str
    """BT-153."""
    quantity: Amount
    """BT-129, up to six decimals."""
    unit: str
    """BT-130, UN/ECE Rec 20: ``C62`` piece, ``HUR`` hour ..."""
    unitPrice: Amount
    """BT-146, net, up to four decimals: per ``baseQuantity`` units when one is given."""
    vatCategory: VatCategory
    """BT-151, UNTDID 5305."""


class LineInput(_LineInputRequired, total=False):
    id: str
    """BT-126; assigned 1..n when absent."""
    description: str
    """BT-154."""
    vatRate: Amount
    """BT-152, percent: required for category S."""
    vatExemptionReason: str
    """BT-120: demanded by the rule set for the exempt-family categories."""
    allowances: Sequence[LineAllowanceChargeInput]
    """BG-27."""
    charges: Sequence[LineAllowanceChargeInput]
    """BG-28."""
    period: PeriodInput
    """BG-26, the period this line covers."""
    orderLineReference: str
    """BT-132, the line of the buyer's purchase order this one bills."""
    note: str
    """BT-127, free text on this line."""
    sellerItemId: str
    """BT-155, the seller's article number."""
    buyerItemId: str
    """BT-156, the buyer's own number for the article."""
    standardItemId: str
    """BT-157, e.g. the GTIN (EAN) on the packaging."""
    standardItemIdScheme: str
    """BT-157-1, the ISO 6523 ICD of ``standardItemId``; ``0160`` (GTIN) when absent."""
    listPrice: Amount
    """BT-148, the price before the discount, at least ``unitPrice``; BT-147 is the difference."""
    baseQuantity: Amount
    """BT-149, how many units ``unitPrice`` and ``listPrice`` are for: 100 for a price per 100."""
    attributes: Sequence[AttributeInput]
    """BG-32, the item's attributes: a colour, a size, an edition; at most 50."""
    originCountry: str
    """BT-159, where the item comes from, ISO 3166-1 alpha-2."""
    classifications: Sequence[ClassificationInput]
    """BT-158, the item's class in one or more schemes; at most 10."""
    netAmount: Amount
    """BT-131 as the seller states it, two decimals at most.

    Written in place of quantity x unit price / base quantity less the line's
    allowances plus its charges, and summed into the totals. For keeping another
    program's line net, rounded its own way; XRechnung warns beyond 0.02 of
    difference from the line's own figures (PEPPOL-EN16931-R120) and refuses
    nothing for it. A parse result leaves it out: the stated net is in
    ``stated["lines"][i]["netAmount"]``.
    """


class AttributeInput(TypedDict):
    """BG-32, one attribute of an item."""

    name: str
    """BT-160, e.g. ``Farbe``."""
    value: str
    """BT-161, e.g. ``Blau``."""


class _ClassificationInputRequired(TypedDict):
    code: str
    """BT-158, e.g. ``43232408``."""
    scheme: str
    """BT-158-1, UNTDID 7143: ``TST`` for UNSPSC, ``IB`` for an ISBN, ``HS`` for customs."""


class ClassificationInput(_ClassificationInputRequired, total=False):
    """BT-158, the item's class in one scheme."""

    version: str
    """BT-158-2, the scheme's version."""


class _PrecedingInvoiceInputRequired(TypedDict):
    number: str
    """BT-25."""


class PrecedingInvoiceInput(_PrecedingInvoiceInputRequired, total=False):
    issueDate: str
    """BT-26, as YYYY-MM-DD."""


class _NoteInputRequired(TypedDict):
    text: str
    """BT-22."""


class NoteInput(_NoteInputRequired, total=False):
    """BG-1, one note."""

    subjectCode: str
    """BT-21, UNTDID 4451: ``AAI`` general information, ``REG`` regulatory
    information, ``ABL`` legal information. UBL writes it as ``#CODE#`` at the
    start of the note.
    """


class _PayeeInputRequired(TypedDict):
    name: str
    """BT-59."""


class PayeeInput(_PayeeInputRequired, total=False):
    """BG-10, the payee when it is not the seller."""

    identifier: str
    """BT-60."""
    identifierScheme: str
    """BT-60-1, the ISO 6523 ICD of ``identifier``. Only with an ``identifier``."""
    registrationId: str
    """BT-61, the register entry."""
    registrationIdScheme: str
    """BT-61-1, the ISO 6523 ICD of ``registrationId``. Only with a ``registrationId``."""


class TaxRepresentativeInput(TypedDict):
    """BG-11, the seller's tax representative."""

    name: str
    """BT-62."""
    vatId: str
    """BT-63."""
    address: AddressInput
    """BG-12."""


class StatedVatInput(TypedDict):
    """One entry of ``InvoiceInput.vatBreakdown``: the VAT charged on one VAT category and rate.

    The service refuses it with a 400 naming the field when the category is not
    one of the nine (``vatBreakdown[i].category``); the rate has more than two
    decimals (``vatBreakdown[i].rate``); the group has no line, allowance or
    charge, or is stated twice (``vatBreakdown[i]``); the amount has more than
    two decimals, is not 0 for Z, E, AE, K, G or O, is 1.00 or more away from
    the computed amount (BR-S-09 and its siblings), or has the opposite sign
    (``vatBreakdown[i].vatAmount``).
    """

    category: VatCategory
    """BT-118 of the group this states."""
    rate: Amount
    """BT-119 of the group, percent, two decimals at most; 20 and ``"20.00"`` are one rate."""
    vatAmount: Amount
    """BT-117, the VAT charged on the group, two decimals at most."""


class DeliverToInput(TypedDict, total=False):
    name: str
    """BT-70, who received the goods."""
    locationId: str
    """BT-71, e.g. a GLN."""
    locationIdScheme: str
    """BT-71-1, ISO 6523 ICD: ``0088`` for a GLN."""
    address: AddressInput
    """BG-15."""


class AttachmentInput(TypedDict, total=False):
    """BG-24, one supporting document.

    A file inside the invoice (content with filename and mimeCode), a link
    (url), or a reference alone. BR-CL-24 permits PDF, PNG, JPEG, CSV, XLSX and
    ODS; BR-DE-22 one use of a filename.
    """

    id: str
    """BT-122; the filename when absent (BR-52)."""
    description: str
    """BT-123."""
    filename: str
    """BT-125-2."""
    mimeCode: str
    """BT-125-1, e.g. ``application/pdf``."""
    content: str
    """BT-125, the file as base64: of the type ``mimeCode`` names."""
    url: str
    """BT-124, an http(s) address the buyer can fetch the document from."""


class SingleTaxablePersonInput(TypedDict):
    """The single taxable person (assujetti unique) a seller is a member of.

    CGI 242 nonies A 5 bis: BG-11 with its name, address and VAT number, and the
    seller's own identifier as a member. The service writes that identifier
    (scheme ``0231``) and the note TXD from it.
    """

    memberId: str
    """The seller's own identifier as a member, 9 digits: BT-29 under scheme ``0231``."""
    name: str
    """BT-62, the single taxable person's name."""
    vatId: str
    """BT-63, its VAT number."""
    address: AddressInput
    """BG-12, its address."""


class _FranceInputRequired(TypedDict):
    recipient: FranceRecipient
    """Who the invoice is for."""
    operation: FranceOperation
    """What is invoiced: the first letter of BT-23."""


class FranceInput(_FranceInputRequired, total=False):
    """What only France asks of an invoice: the ``france`` field of the request.

    Required with ``profile="france"``, and a 400 naming ``france`` with any
    other profile. What France shares with the rest of EN 16931 has a field of
    its own: a SIREN is ``registrationId`` with ``registrationIdScheme``
    ``"0002"``, BT-34 and BT-49 are ``electronicAddress`` with their scheme,
    BG-15 is ``deliverTo``, BT-13 (a public buyer's engagement number) is
    ``orderReference``.

    The request is checked before anything is written, and the first mistake
    found is a 400 whose ``detail`` names the field, and the rule or article it
    comes from where one applies (a BR-FR rule, a CGI article).
    """

    stage: FranceStage
    """The digit of BT-23: ``standard`` (an ordinary invoice) when absent."""
    vatOnDebits: bool
    """The option to pay VAT on debits (BT-8); the invoice then says so in the
    prescribed words. Only for services: with ``operation: "goods"`` it is a 400
    naming ``france.vatOnDebits``. False when absent.
    """
    vatFranchise: bool
    """The seller does not charge VAT (franchise en base, CGI 293 B).

    Every line, allowance and charge is category E, and a line in another
    category is a 400 naming it. BT-121 is ``VATEX-FR-FRANCHISE``, and BT-120
    the prescribed words unless you give a ``vatExemptionReason``. False when
    absent.
    """
    discountTerms: str
    """The discount for early payment, or its absence, in words: the note AAB.
    Left out, the note says there is no discount.
    """
    latePenalty: str
    """The rate of the late-payment penalty in words: the note PMD. Left out,
    the note gives the legal rate.
    """
    recoveryFee: str
    """The fixed fee for the cost of recovering a late payment, in words: the
    note PMT. Left out, EUR 40, as D441-5 sets it.
    """
    serviceCode: str
    """The code service of a public buyer, BT-46 under scheme ``0224`` (BR-FR-CPRO-11).

    Chorus Pro may require it for a given buyer, as it may require an
    engagement number in ``orderReference`` instead. Letters, digits, hyphen,
    underscore and point. It is written in CII only: with ``syntax="ubl"`` or a
    ZUGFeRD PDF it is a 400 naming ``france.serviceCode``.
    """
    singleTaxablePerson: SingleTaxablePersonInput
    """The single taxable person (assujetti unique) the seller is a member of."""
    billingAddress: AddressInput
    """The address the buyer is billed at, when it is not the buyer's own (L441-9).

    Printed on the page only: EN 16931 has no term for it, so the XML does not
    carry it.
    """


class _InvoiceInputRequired(TypedDict):
    invoiceNumber: str
    """BT-1."""
    issueDate: str
    """BT-2, as YYYY-MM-DD."""
    currency: str
    """BT-5, ISO 4217: e.g. ``EUR``."""
    seller: PartyInput
    buyer: PartyInput
    lines: Sequence[LineInput]


class InvoiceInput(_InvoiceInputRequired, total=False):
    """The invoice to generate: the JSON body of ``POST /v1/invoices``.

    Send lines; every total is computed server-side in decimal arithmetic. Money
    fields accept strings as well as numbers: ``"19.90"`` survives JSON without
    ever touching a float, which is the safest way to carry an amount.

    Structural minimums are typed here; whether a *combination* is permitted is
    the rule set's verdict: violations surface as ``InvoiceNotPermittedError``
    naming the exact rule, not as client-side guesses.
    """

    typeCode: str
    """BT-3, UNTDID 1001; ``"380"`` when absent.

    ``"381"`` credit note, ``"384"`` corrected invoice, ``"326"`` partial,
    ``"389"`` self-billed, ``"875"`` to ``"877"`` construction.
    """
    precedingInvoices: Sequence[PrecedingInvoiceInput]
    """BG-3, the invoices this one corrects, credits or settles. CII carries one."""
    dueDate: str
    """BT-9. Payable invoices need this or paymentTerms (BR-CO-25)."""
    deliveryDate: str
    """BT-72. Omitting it and invoicePeriod draws an advisory from the rule set."""
    deliverTo: DeliverToInput
    """BG-13: where the supply went. Category K needs its country (BR-IC-12)."""
    invoicePeriod: PeriodInput
    """BG-14, the period a monthly or yearly invoice covers."""
    buyerReference: str
    """BT-10: the Leitweg-ID for public-sector buyers, else the buyer's own
    reference. Mandatory in XRechnung (BR-DE-15), optional in EN 16931.
    """
    orderReference: str
    """BT-13, the buyer's purchase order number."""
    contractReference: str
    """BT-12."""
    projectReference: str
    """BT-11."""
    despatchAdviceReference: str
    """BT-16, the delivery note (Lieferschein)."""
    salesOrderReference: str
    """BT-14, the seller's own order number: the order confirmation.

    UBL writes it beside the buyer's order number, and ``NA`` there when
    ``orderReference`` is absent.
    """
    tenderReference: str
    """BT-17, the tender or lot the invoice belongs to."""
    invoicedObject: str
    """BT-18, what is billed, by its number: a meter, a subscription, a vehicle."""
    invoicedObjectScheme: str
    """BT-18-1, the UNTDID 1153 code of ``invoicedObject``, e.g. ``AAA``.

    Only with an ``invoicedObject``: alone it is a 400.
    """
    buyerAccountingReference: str
    """BT-19, where the buyer books the invoice: a cost centre, an account."""
    attachments: Sequence[AttachmentInput]
    """BG-24, supporting documents: at most 20, their files 3 MB together."""
    note: str
    """BT-22, the first note, which has no subject code (BT-21).

    A note with a subject code goes in ``notes``.
    """
    notes: Sequence[NoteInput]
    """BG-1, further notes after ``note``, each with what it is about; at most 50.

    With ``profile="france"`` none may have the subject code PMT, PMD, AAB, BAR,
    ADN or TXD: the ``france`` object writes those notes, and one here is a 400.
    """
    payee: PayeeInput
    """BG-10, who is paid when it is not the seller: a factoring company that
    bought the claim. The ZUGFeRD page names it above the bank account.
    """
    taxRepresentative: TaxRepresentativeInput
    """BG-11, the seller's tax representative.

    With ``profile="france"`` it takes the place ``France.singleTaxablePerson``
    would: the two together are a 400.
    """
    payment: PaymentInput
    """BG-16. Required by XRechnung (BR-DE-1): without it an XRechnung is a 422.

    With ``profile="en16931"`` it may be left out, for an invoice already paid
    or settled another way.
    """
    vatBreakdown: Sequence[StatedVatInput]
    """The VAT you charged per VAT category and rate (BT-117), in place of the
    computed round2(taxable x rate / 100), under every profile; at most 100.

    Every entry needs a line, allowance or charge in its group; a group without
    an entry keeps the computed amount. Leaving it out, or sending an empty list,
    changes nothing. See ``StatedVatInput`` for what is refused.
    """
    paymentTerms: str
    """BT-20."""
    allowances: Sequence[AllowanceChargeInput]
    """BG-20, allowances on the whole document."""
    charges: Sequence[AllowanceChargeInput]
    """BG-21, charges on the whole document: freight, packaging."""
    prepaidAmount: Amount
    """BT-113, already paid; the amount due is the total less this."""
    taxCurrency: str
    """BT-6, the currency the VAT is accounted in when it is not ``currency``.

    ISO 4217: French law lets an invoice be in any currency if its VAT is
    stated in euros. Under every profile it comes with ``vatTotalInTaxCurrency``
    and is another currency than ``currency``: one without the other, or the
    invoice's own currency, is a 400 (BR-53). Written only when given. With
    ``profile="france"`` it must be ``EUR`` (BR-FR-CO-12), and is ``EUR`` when
    you give none for an invoice in another currency.
    """
    vatTotalInTaxCurrency: Amount
    """BT-111, the invoice's VAT total in ``taxCurrency``, two decimals.

    You state it: an exchange rate is a fact about the day, not arithmetic. With
    ``profile="france"``, an invoice whose ``currency`` is not EUR needs it
    (BR-FR-CO-12).
    """
    france: FranceInput
    """What only France asks of an invoice.

    Required with ``profile="france"``, and a 400 naming ``france`` with any
    other profile.
    """


# ---------------------------------------------------------------------------
# What generation returns
# ---------------------------------------------------------------------------


class CustomerQuota(TypedDict):
    """A customer's ceiling as a generation reports it."""

    used: int
    limit: int


class GeneratedInvoice(TypedDict):
    """What generation returns: the document, plus the provenance headers."""

    xml: str
    """The XML document, exactly as the API returned it."""
    rulesetVersion: Optional[str]
    """The rule set that validated the document before it left, e.g. ``v2026-01-31``."""
    scenario: Optional[str]
    """The scenario the document passed, e.g. ``EN16931 XRechnung (UBL Invoice)``."""
    ignoredFields: List[str]
    """Fields of the invoice data that no part of an invoice knows.

    They are in no document, e.g. ``lines[0].articleNumber``. Empty when every
    field was used.
    """
    customer: Optional[str]
    """The customer the invoice was counted for, as the service sent it back."""
    customerQuota: Optional[CustomerQuota]
    """For a customer with a monthly ceiling: its invoices this month before
    this one, and the ceiling.
    """
    nextRelease: Optional[GeneratedNextRelease]
    """Under ``profile="peppol"``, while the next OpenPeppol release is published
    but not yet mandatory: what it says of the document. It never refused it.
    ``None`` otherwise, and when the service's headers are incomplete.
    """


class GeneratedNextRelease(TypedDict):
    """The next OpenPeppol release's word on a generated Peppol BIS document.

    From the ``X-Normapi-Next-Ruleset`` headers.
    """

    rulesetVersion: str
    """The release, e.g. ``Peppol BIS Billing 3.1.0 (OpenPeppol, CEN 1.3.17)``."""
    mandatoryFrom: str
    """The day it starts judging, in UTC, e.g. ``2027-02-22``."""
    acceptable: bool
    """The verdict it would give: ``False`` means fix the data before that day."""
    findingCodes: List[str]
    """The codes of what it adds, errors and warnings, each once.

    Explain each with ``explain_rule(code, rules="peppol")``. Empty when it adds
    nothing.
    """


class GeneratedInvoicePdf(TypedDict):
    """A ZUGFeRD hybrid: the readable PDF with the validated invoice embedded."""

    pdf: bytes
    """PDF/A-3 bytes: write them to a file and the invoice is ready to send."""
    rulesetVersion: Optional[str]
    scenario: Optional[str]
    """The rules the embedded invoice passed, e.g. ``EN16931 XRechnung (CII)``."""
    ignoredFields: List[str]
    """As for ``GeneratedInvoice``: the fields no document took up."""
    letterhead: Optional[str]
    """The id of the letterhead the PDF is printed on (``X-Normapi-Letterhead``).

    ``None`` when it is not, and for an account without a letterhead, which the
    service sends no header for. See ``letterheadSkipped``.
    """
    letterheadSkipped: Optional[str]
    """Why an account's letterhead was left out (``X-Normapi-Letterhead-Skipped``).

    ``requested`` (``letterhead="none"``), ``customer-call`` (a call for one of
    your customers), ``seller-mismatch`` (the letterhead names another seller
    than the invoice's), ``needs-confirmation`` (its warnings wait for
    confirmation in the dashboard) or ``recheck-failed`` (it failed the check
    that follows an update of NormAPI). ``None`` when the PDF is printed on it
    and when the account has none. A reason a later service adds comes through
    as the service sent it.
    """
    customer: Optional[str]
    customerQuota: Optional[CustomerQuota]


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


class CustomerCounts(TypedDict):
    """A customer's numbers for a month: ``generated`` is what to bill it on."""

    generated: int
    """Invoices generated (2xx)."""
    refused: int
    """Generations refused with a 4xx: the data, a limit or the ceiling."""
    calls: Dict[str, int]
    """Calls per endpoint, every status: ``generate``, ``validate``, and any other."""


class CustomerMonth(CustomerCounts):
    customer: str
    monthlyInvoices: Optional[int]
    """The ceiling in force now, or ``None`` without one."""


class CustomerPage(TypedDict):
    """One page of ``list_customers``."""

    month: str
    """``YYYY-MM``."""
    customers: List[CustomerMonth]
    """Most invoices generated first."""
    withoutCustomer: Optional[CustomerCounts]
    """The calls that named no customer; ``None`` for a key bound to a customer."""
    nextCursor: Optional[str]
    """Pass as ``cursor`` for the next page; ``None`` on the last."""


class CustomerAllowance(TypedDict):
    customer: str
    monthlyInvoices: int


# ---------------------------------------------------------------------------
# An incoming invoice, read
# ---------------------------------------------------------------------------


class ParseSource(TypedDict):
    kind: Literal["xml", "pdf"]
    attachment: Optional[str]
    """For a PDF, the embedded file the invoice was read from, e.g. ``factur-x.xml``."""


class NotMappedValue(TypedDict):
    """A value of the document that the result does not carry.

    One the invoice shape has no place for (a line's accounting reference, a
    buyer's legal form), one that cannot be read as what it should be (a date
    that is no date), or a repetition of something the shape holds once: the
    first is read, the rest listed here.
    """

    path: str
    """Where, without positions: ``/Invoice/cac:InvoiceLine/cbc:AccountingCost``."""
    count: int
    """How often: once per line for a line-level element."""


class StatedAdjustment(TypedDict):
    amount: Optional[str]
    """As stated: where the invoice has a percentage, the amount the document derived from it."""


class StatedVatBreakdown(TypedDict):
    category: Optional[str]
    """BT-118."""
    rate: Optional[str]
    """BT-119."""
    taxableAmount: Optional[str]
    """BT-116."""
    vatAmount: Optional[str]
    """BT-117."""
    exemptionReason: Optional[str]
    """BT-120: also on every line, allowance and charge of the group."""
    exemptionReasonCode: Optional[str]
    """BT-121, which the invoice shape does not carry."""


class StatedLine(TypedDict):
    netAmount: Optional[str]
    """BT-131."""
    priceDiscount: Optional[str]
    """BT-147: the invoice shape derives it from listPrice and unitPrice."""
    allowances: List[StatedAdjustment]
    """One per entry of the line's allowances."""
    charges: List[StatedAdjustment]
    """One per entry of the line's charges."""


class StatedAmounts(TypedDict):
    """The amounts the document states that generation computes, exactly as written.

    ``"336.9"`` stays ``"336.9"``, and none of them passed through a float.
    ``None`` where the document states none. Whether they add up is the rule
    set's question: ask with ``validate=True``.
    """

    lineTotal: Optional[str]
    """BT-106, the sum of the line nets."""
    allowanceTotal: Optional[str]
    """BT-107."""
    chargeTotal: Optional[str]
    """BT-108."""
    netTotal: Optional[str]
    """BT-109, the total without VAT."""
    vatTotal: Optional[str]
    """BT-110, in the invoice currency."""
    vatAccountingCurrency: Optional[str]
    """BT-6, when VAT is also accounted in another currency."""
    vatTotalInAccountingCurrency: Optional[str]
    """BT-111, the VAT total in that currency."""
    grossTotal: Optional[str]
    """BT-112, the total with VAT."""
    prepaidAmount: Optional[str]
    """BT-113: also in ``invoice.prepaidAmount``."""
    roundingAmount: Optional[str]
    """BT-114."""
    amountDue: Optional[str]
    """BT-115."""
    vatBreakdown: List[StatedVatBreakdown]
    """BG-23, one entry per VAT category and rate."""
    lines: List[StatedLine]
    """One per entry of ``invoice.lines``, in the same order."""
    allowances: List[StatedAdjustment]
    """One per entry of ``invoice.allowances``."""
    charges: List[StatedAdjustment]
    """One per entry of ``invoice.charges``."""


class _ParsedAddressRequired(TypedDict):
    street: Optional[str]
    city: Optional[str]
    postcode: Optional[str]
    country: Optional[str]


class ParsedAddress(_ParsedAddressRequired, total=False):
    line2: Optional[str]
    line3: Optional[str]
    countrySubdivision: Optional[str]


class ParsedAddressPartial(TypedDict, total=False):
    """A ``ParsedAddress`` read leniently: every part may be absent or ``None``."""

    street: Optional[str]
    city: Optional[str]
    postcode: Optional[str]
    country: Optional[str]
    line2: Optional[str]
    line3: Optional[str]
    countrySubdivision: Optional[str]


class ParsedPeriod(TypedDict):
    startDate: Optional[str]
    endDate: Optional[str]


class ParsedPrecedingInvoice(TypedDict):
    number: Optional[str]
    issueDate: Optional[str]


class _ParsedNoteRequired(TypedDict):
    text: str


class ParsedNote(_ParsedNoteRequired, total=False):
    """``NoteInput`` as a document holds it."""

    subjectCode: Optional[str]
    """Absent for a note without one."""


class _ParsedPayeeRequired(TypedDict):
    name: str
    identifier: Optional[str]
    registrationId: Optional[str]


class ParsedPayee(_ParsedPayeeRequired, total=False):
    """``PayeeInput`` as a document holds it; a payee without a name is not read (BR-17)."""

    identifierScheme: Optional[str]
    registrationIdScheme: Optional[str]


class ParsedTaxRepresentative(TypedDict):
    """``TaxRepresentativeInput`` as a document holds it.

    Read only when name, VAT id and address are all there.
    """

    name: str
    vatId: str
    address: ParsedAddress


class _ParsedIdentifierRequired(TypedDict):
    id: str


class ParsedIdentifier(_ParsedIdentifierRequired, total=False):
    """``IdentifierInput`` as a document holds it."""

    scheme: Optional[str]


class _ParsedAccountRequired(TypedDict):
    iban: str


class ParsedAccount(_ParsedAccountRequired, total=False):
    """``AccountInput`` as a document holds it."""

    accountName: Optional[str]
    bic: Optional[str]


class ParsedAttribute(TypedDict):
    """``AttributeInput`` as a document holds it."""

    name: str
    value: str


class _ParsedClassificationRequired(TypedDict):
    code: str
    scheme: str


class ParsedClassification(_ParsedClassificationRequired, total=False):
    """``ClassificationInput`` as a document holds it."""

    version: Optional[str]


class ParsedDeliverTo(TypedDict):
    name: Optional[str]
    locationId: Optional[str]
    locationIdScheme: Optional[str]
    address: Optional[ParsedAddress]


class ParsedAttachment(TypedDict):
    id: Optional[str]
    description: Optional[str]
    filename: Optional[str]
    mimeCode: Optional[str]
    content: Optional[str]
    """The file as base64."""
    url: Optional[str]


class ParsedContact(TypedDict):
    name: Optional[str]
    phone: Optional[str]
    email: Optional[str]


class _ParsedPartyRequired(TypedDict):
    name: Optional[str]
    identifier: Optional[str]
    vatId: Optional[str]
    taxNumber: Optional[str]
    electronicAddress: Optional[str]
    electronicAddressScheme: Optional[str]
    address: Optional[ParsedAddress]
    contact: Optional[ParsedContact]
    tradingName: Optional[str]
    registrationId: Optional[str]
    registrationIdScheme: Optional[str]
    legalInformation: Optional[str]


class ParsedParty(_ParsedPartyRequired, total=False):
    identifierScheme: Optional[str]
    """BT-29-1 / BT-46-1, the ISO 6523 ICD of ``identifier``; absent or ``None``
    where the document has none.
    """
    additionalIdentifiers: Optional[List[ParsedIdentifier]]
    """The seller's further identifiers; the buyer has none."""


class ParsedCard(TypedDict):
    number: Optional[str]
    holder: Optional[str]
    network: Optional[str]
    """``None`` in CII, which has no place for it."""


class ParsedDirectDebit(TypedDict):
    mandateReference: Optional[str]
    creditorId: Optional[str]
    debitedAccount: Optional[str]


class _ParsedPaymentRequired(TypedDict):
    meansCode: Optional[str]
    iban: Optional[str]
    reference: Optional[str]
    meansText: Optional[str]
    accountName: Optional[str]
    bic: Optional[str]
    card: Optional[ParsedCard]
    directDebit: Optional[ParsedDirectDebit]


class ParsedPayment(_ParsedPaymentRequired, total=False):
    additionalAccounts: Optional[List[ParsedAccount]]
    """Further accounts, from further payment means of the same code that hold
    an account and nothing else.
    """


class ParsedLineAllowanceCharge(TypedDict):
    """With a percentage, ``percent`` and ``baseAmount`` are set and ``amount`` is ``None``."""

    amount: Optional[float]
    percent: Optional[float]
    baseAmount: Optional[float]
    reason: Optional[str]
    reasonCode: Optional[str]


class ParsedAllowanceCharge(ParsedLineAllowanceCharge):
    vatCategory: Optional[str]
    vatRate: Optional[float]
    vatExemptionReason: Optional[str]


class _ParsedLineRequired(TypedDict):
    id: Optional[str]
    name: Optional[str]
    description: Optional[str]
    quantity: Optional[float]
    unit: Optional[str]
    unitPrice: Optional[float]
    vatCategory: Optional[str]
    vatRate: Optional[float]
    vatExemptionReason: Optional[str]
    allowances: List[ParsedLineAllowanceCharge]
    charges: List[ParsedLineAllowanceCharge]
    period: Optional[ParsedPeriod]
    orderLineReference: Optional[str]
    note: Optional[str]
    sellerItemId: Optional[str]
    buyerItemId: Optional[str]
    standardItemId: Optional[str]
    standardItemIdScheme: Optional[str]
    listPrice: Optional[float]
    baseQuantity: Optional[float]


class ParsedLine(_ParsedLineRequired, total=False):
    attributes: Optional[List[ParsedAttribute]]
    originCountry: Optional[str]
    classifications: Optional[List[ParsedClassification]]
    """A classification is read when its scheme has the form of a code (one to
    three capitals or digits); any other is in ``notMapped``.
    """
    netAmount: Optional[float]
    """Absent from what the service reads: the stated line net is in
    ``stated["lines"][i]["netAmount"]``, and generation computes its own unless
    you copy the stated one in.
    """


class ParsedSingleTaxablePerson(TypedDict, total=False):
    """BG-11, read as leniently as ``ParsedFrance``: every part may be absent or ``None``."""

    memberId: Optional[str]
    """The seller's identifier under scheme ``0231``."""
    name: Optional[str]
    """BT-62."""
    vatId: Optional[str]
    """BT-63."""
    address: Optional[ParsedAddressPartial]
    """BG-12."""


class ParsedFrance(TypedDict, total=False):
    """``FranceInput`` as a document holds it.

    Every part may be absent or ``None``: what the service leaves out, or the
    document does not say, is not a failure, and a part a later service adds is
    kept as it was sent. The values of the three closed lists come through as
    text whatever they are, typed with the values this version knows so that an
    editor suggests them. A part of the wrong type is read as absent, never as a
    reason to refuse the result.
    """

    recipient: Union[FranceRecipient, str, None]
    """Who the invoice is for."""
    operation: Union[FranceOperation, str, None]
    """The letter of BT-23."""
    stage: Union[FranceStage, str, None]
    """The digit of BT-23."""
    vatOnDebits: Optional[bool]
    """BT-8."""
    vatFranchise: Optional[bool]
    """BT-121 ``VATEX-FR-FRANCHISE``."""
    discountTerms: Optional[str]
    """The note AAB."""
    latePenalty: Optional[str]
    """The note PMD."""
    recoveryFee: Optional[str]
    """The note PMT."""
    serviceCode: Optional[str]
    """BT-46 under scheme ``0224``."""
    singleTaxablePerson: Optional[ParsedSingleTaxablePerson]
    """BG-11, and the seller's identifier under scheme ``0231``."""
    billingAddress: Optional[ParsedAddressPartial]
    """The address the buyer is billed at, when it is not its own: EN 16931 has
    no term for it, so a document has none.
    """


class _ParsedInvoiceDataRequired(TypedDict):
    invoiceNumber: Optional[str]
    issueDate: Optional[str]
    typeCode: str
    """``"380"`` when the document states none, as in a request."""
    precedingInvoices: List[ParsedPrecedingInvoice]
    dueDate: Optional[str]
    deliveryDate: Optional[str]
    deliverTo: Optional[ParsedDeliverTo]
    invoicePeriod: Optional[ParsedPeriod]
    currency: Optional[str]
    buyerReference: Optional[str]
    orderReference: Optional[str]
    contractReference: Optional[str]
    projectReference: Optional[str]
    despatchAdviceReference: Optional[str]
    attachments: List[ParsedAttachment]
    note: Optional[str]
    """The first note when it has no subject code, else ``None``.

    Every other note is in ``notes``.
    """
    seller: Optional[ParsedParty]
    buyer: Optional[ParsedParty]
    payment: Optional[ParsedPayment]
    paymentTerms: Optional[str]
    allowances: List[ParsedAllowanceCharge]
    charges: List[ParsedAllowanceCharge]
    prepaidAmount: Optional[float]
    lines: List[ParsedLine]


class ParsedInvoiceData(_ParsedInvoiceDataRequired, total=False):
    """``InvoiceInput`` as a document holds it: every field present, ``None`` where
    the document has no value.

    An incoming invoice can lack what generation requires, so the required
    fields are nullable here too; send it back as it is and the service names
    the first gap in a 400. Amounts are JSON numbers; the exact decimals are in
    ``StatedAmounts``.

    The fields that came after the first release may be absent or ``None``
    where the document has none: ``france``, ``taxCurrency`` and
    ``vatTotalInTaxCurrency`` here, and a party's ``identifierScheme``; since
    0.13 the notes, references, payee and tax representative here, a party's
    ``additionalIdentifiers``, an address's ``line2``, ``line3`` and
    ``countrySubdivision``, the payment's ``additionalAccounts``, and a line's
    ``attributes``, ``originCountry``, ``classifications`` and ``netAmount``. A
    German invoice has no ``france``. They are read leniently: one of the wrong
    type is read as absent, and never costs you the result.
    """

    taxCurrency: Optional[str]
    """BT-6, when VAT is also accounted in another currency; also in
    ``stated.vatAccountingCurrency``.
    """
    vatTotalInTaxCurrency: Optional[float]
    """BT-111, in ``taxCurrency``; the exact decimals are in
    ``stated.vatTotalInAccountingCurrency``.
    """
    france: Optional[ParsedFrance]
    """What the document says that only France asks of an invoice.

    Its cadre de facturation (BT-23), its coded notes, its single taxable
    person. Present for an invoice the service reads as French, with the
    profile ``france``; absent from every other answer, a German invoice's
    included.
    """
    salesOrderReference: Optional[str]
    """BT-14."""
    tenderReference: Optional[str]
    """BT-17."""
    invoicedObject: Optional[str]
    """BT-18."""
    invoicedObjectScheme: Optional[str]
    """BT-18-1."""
    buyerAccountingReference: Optional[str]
    """BT-19."""
    notes: Optional[List[ParsedNote]]
    """BG-1, the notes after ``note``, each with its subject code.

    In a French invoice the notes the ``france`` object holds are not here.
    """
    payee: Optional[ParsedPayee]
    """BG-10."""
    taxRepresentative: Optional[ParsedTaxRepresentative]
    """BG-11."""


class ParseResult(TypedDict):
    """An incoming invoice, read: what ``parse`` returns.

    ``invoice`` is in the shape ``generate_invoice`` takes, so a document can be
    read, changed and generated again. The amounts generation computes are not
    part of that shape; ``stated`` has them as the document states them.
    ``notMapped`` lists every value of the document that this result does not
    carry: nothing is lost without a trace.
    """

    syntax: Syntax
    documentKind: Literal["invoice", "creditNote"]
    """UBL says so by its root element; in CII the type code (BT-3) decides."""
    source: ParseSource
    specificationId: Optional[str]
    """BT-24, the rules the document declares."""
    businessProcess: Optional[str]
    """BT-23."""
    profile: Optional[Profile]
    """The ``Profile`` that declares exactly this BT-24.

    What to pass to generate the invoice again under the same rules. ``france``
    for an invoice the service reads as French, whose ``invoice.france`` then
    holds what France adds. ``None`` for any other declaration (XRechnung 2.x, a
    ZUGFeRD BASIC or EXTENDED profile ...) and for a profile this version of the
    client does not know, which a later service may name: the rest of the result
    is still read.
    """
    invoice: ParsedInvoiceData
    stated: StatedAmounts
    notMapped: List[NotMappedValue]
    validation: Optional[ValidationResult]
    """With ``validate=True``, the verdict; otherwise ``None``."""
