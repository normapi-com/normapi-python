"""The type surface of profile "france" and of 0.13's terms, checked by mypy and run by nothing.

A port of the TypeScript client's ``types.check.ts``: ``mypy --strict`` compiles
this file against the package. A line carrying ``# type: ignore[...]`` must NOT
type-check (``--strict`` reports an ignore that suppresses nothing, which is how
an unexpected pass is caught, the way ``@ts-expect-error`` does it); every other
line must.
"""

from __future__ import annotations

from typing import List, Optional, get_args

from normapi import (
    FranceInput,
    GeneratedInvoice,
    GeneratedNextRelease,
    InvoiceInput,
    LineInput,
    NextRelease,
    ParsedFrance,
    ParsedInvoiceData,
    ParsedNote,
    ParsedTaxRepresentative,
    ParseResult,
    PartyInput,
    PdfLanguage,
    Profile,
    RuleInfo,
    SingleTaxablePersonInput,
    ValidationResult,
    generate_invoice,
)
from normapi.client import NormAPI

# The profiles a caller can ask for, and the language of the page.

profiles: List[Profile] = ["xrechnung", "en16931", "france"]
unknown_profile: Profile = "austria"  # type: ignore[assignment]  # a profile the service does not write

languages: List[PdfLanguage] = ["de", "en", "fr"]
italian: PdfLanguage = "it"  # type: ignore[assignment]  # the page is German, English or French
british_english: PdfLanguage = "en-GB"  # type: ignore[assignment]  # the two letters

client = NormAPI()
client.generate_invoice_pdf({}, profile="france", pdf_language="fr")  # type: ignore[arg-type]
client.generate_invoice_pdf({}, pdf_language="it")  # type: ignore[arg-type]
client.generate_invoice({}, syntax="cii", profile="france", pdf_language="de")  # type: ignore[arg-type]
client.generate_invoice({}, syntax="xml")  # type: ignore[arg-type]
client.generate_invoice({}, profile="austria")  # type: ignore[arg-type]
client.generate_invoice_pdf({}, letterhead="maybe")  # type: ignore[arg-type]
client.validate("<I/>", rules="spain")  # type: ignore[arg-type]
client.validate("<I/>", rules="france", customer=None)
client.validate("<I/>", customer="tenant-1")
client.validate("<I/>", customer=3)  # type: ignore[arg-type]
client.parse(b"<I/>", validate=True)
client.parse("<I/>", validate="yes")  # type: ignore[arg-type]
client.validate(12)  # type: ignore[arg-type]
client.get_customer("t", month="2026-10")
client.set_customer_allowance("t", "500")  # type: ignore[arg-type]
NormAPI(max_retries=3)  # type: ignore[call-arg]
NormAPI("nk_live_x")  # type: ignore[call-arg]  # options are keywords

# The france object: the recipient and the operation are the two required parts.

least: FranceInput = {"recipient": "business", "operation": "goods"}

taxable_person: SingleTaxablePersonInput = {
    "memberId": "123456789",
    "name": "Groupe Exemple",
    "vatId": "FR37200000008",
    "address": {"city": "Lyon", "postcode": "69002", "country": "FR"},
}

most: FranceInput = {
    "recipient": "public",
    "operation": "mixed",
    "stage": "final",
    "vatOnDebits": True,
    "vatFranchise": False,
    "discountTerms": "Pas d’escompte",
    "latePenalty": "Trois fois le taux d’intérêt légal",
    "recoveryFee": "Indemnité forfaitaire : 40 EUR",
    "serviceCode": "SERV-ACHATS",
    "singleTaxablePerson": taxable_person,
    "billingAddress": {
        "street": "3 quai des Chartrons",
        "city": "Bordeaux",
        "postcode": "33000",
        "country": "FR",
    },
}

no_recipient: FranceInput = {"operation": "goods"}  # type: ignore[typeddict-item]
no_operation: FranceInput = {"recipient": "business"}  # type: ignore[typeddict-item]
person: FranceInput = {"recipient": "person", "operation": "goods"}  # type: ignore[typeddict-item]
rental: FranceInput = {"recipient": "business", "operation": "rental"}  # type: ignore[typeddict-item]
partial: FranceInput = {"recipient": "business", "operation": "goods", "stage": "partial"}  # type: ignore[typeddict-item]
debits: FranceInput = {"recipient": "business", "operation": "services", "vatOnDebits": "yes"}  # type: ignore[typeddict-item]
no_address: SingleTaxablePersonInput = {"memberId": "1", "name": "G", "vatId": "FR1"}  # type: ignore[typeddict-item]
no_country: FranceInput = {
    "recipient": "business",
    "operation": "goods",
    "billingAddress": {"city": "Bordeaux", "postcode": "33000"},  # type: ignore[typeddict-item]
}

# The general fields, for every profile: the identifier scheme, BT-6 and BT-111.

schemed: PartyInput = {
    "name": "Atelier Exemple SAS",
    "identifier": "12345678900019",
    "identifierScheme": "0009",
    "address": {"city": "Lyon", "postcode": "69002", "country": "FR"},
}

french: InvoiceInput = {
    "invoiceNumber": "FA-2026-0042",
    "issueDate": "2026-11-12",
    "currency": "USD",
    "taxCurrency": "EUR",
    "vatTotalInTaxCurrency": "46.80",
    "seller": schemed,
    "buyer": {
        "name": "Boulangerie Modèle SARL",
        "address": {"city": "Villeurbanne", "postcode": "69100", "country": "FR"},
    },
    "payment": {"meansCode": "58"},
    "lines": [
        {
            "name": "Conseil",
            "quantity": 2,
            "unit": "HUR",
            "unitPrice": "120.00",
            "vatCategory": "S",
            "vatRate": 20,
        }
    ],
    "france": most,
}

with_number: InvoiceInput = {**french, "vatTotalInTaxCurrency": 46.8}
numeric_currency: InvoiceInput = {**french, "taxCurrency": 978}  # type: ignore[typeddict-item]
france_as_text: InvoiceInput = {**french, "france": "france"}  # type: ignore[typeddict-item]
bad_category: InvoiceInput = {
    **french,
    "lines": [
        {"name": "x", "quantity": 1, "unit": "C62", "unitPrice": 1, "vatCategory": "X"}  # type: ignore[typeddict-item]
    ],
}

# A parse result: the profile this version knows or None, and the French fields as
# read. Whatever the service leaves out or sends as null is read as absent or None,
# and a value of a list this version does not know is a string.


def read(result: ParseResult, validation: ValidationResult) -> None:
    profile: Optional[Profile] = result["profile"]
    france: Optional[ParsedFrance] = result["invoice"].get("france")
    recipient: Optional[str] = france.get("recipient") if france else None
    flag: Optional[bool] = france.get("vatOnDebits") if france else None
    seller = result["invoice"]["seller"]
    scheme: Optional[str] = seller.get("identifierScheme") if seller else None
    tax_currency: Optional[str] = result["invoice"].get("taxCurrency")
    vat_total: Optional[float] = result["invoice"].get("vatTotalInTaxCurrency")
    numeric_profile: Optional[int] = result["profile"]  # type: ignore[assignment]  # a name, never a number
    acceptable: bool = validation["acceptable"]
    rules: Optional[str] = validation.get("rules")
    print(
        profile,
        recipient,
        flag,
        scheme,
        tax_currency,
        vat_total,
        numeric_profile,
        acceptable,
        rules,
    )


empty: ParsedFrance = {}
nothing: ParsedFrance = {
    "recipient": None,
    "operation": None,
    "stage": None,
    "vatOnDebits": None,
    "vatFranchise": None,
    "discountTerms": None,
    "latePenalty": None,
    "recoveryFee": None,
    "serviceCode": None,
    "singleTaxablePerson": None,
    "billingAddress": None,
}
later: ParsedFrance = {"recipient": "marketplace", "operation": "rental", "stage": "partial"}
partial_person: ParsedFrance = {
    "singleTaxablePerson": {"name": "Groupe Exemple", "address": {"city": "Lyon"}}
}
numeric_recipient: ParsedFrance = {"recipient": 3}  # type: ignore[typeddict-item]
text_flag: ParsedFrance = {"vatOnDebits": "yes"}  # type: ignore[typeddict-item]

# What was read goes back to generation as it is.


def back_again(invoice: ParsedInvoiceData) -> None:
    generate_invoice(invoice)
    generate_invoice(invoice, profile="france")
    client.generate_invoice(invoice, syntax="cii")


# The terms generation carries since the API of 14 December 2026 (0.13), and the
# stated VAT of 2 December: every one optional, for every profile.

software: LineInput = {
    "name": "Softwareentwicklung",
    "quantity": 24,
    "unit": "HUR",
    "unitPrice": "95.00",
    "vatCategory": "S",
    "vatRate": 19,
    "netAmount": "2280.00",
    "originCountry": "DE",
    "attributes": [{"name": "Abrechnung", "value": "nach Aufwand"}],
    "classifications": [
        {"code": "81111500", "scheme": "TST", "version": "19.0501"},
        {"code": "8471", "scheme": "HS"},
    ],
}

carried: InvoiceInput = {
    "invoiceNumber": "RE-2026-9001",
    "issueDate": "2026-12-17",
    "currency": "EUR",
    "salesOrderReference": "AB-4711",
    "tenderReference": "LOS-3",
    "invoicedObject": "ZAEHLER-0815",
    "invoicedObjectScheme": "AAA",
    "buyerAccountingReference": "KST-4711",
    "note": "Fiktive Beispielrechnung",
    "notes": [{"text": "Lieferung in zwei Teilen.", "subjectCode": "AAI"}, {"text": "Ohne Code"}],
    "seller": {
        "name": "Muster Software GmbH",
        "identifier": "4000001000005",
        "identifierScheme": "0088",
        "additionalIdentifiers": [{"id": "123456789", "scheme": "0060"}, {"id": "K-77"}],
        "address": {
            "street": "Beispielstraße 12",
            "line2": "Hinterhaus, 2. OG",
            "line3": "Zugang über den Hof",
            "city": "Berlin",
            "postcode": "10115",
            "countrySubdivision": "Berlin",
            "country": "DE",
        },
    },
    "buyer": {"name": "Beispiel Handel AG", "address": {"country": "DE"}},
    "payee": {
        "name": "Beispiel Factoring GmbH",
        "identifier": "4000001000012",
        "identifierScheme": "0088",
        "registrationId": "HRB 98765",
    },
    "taxRepresentative": {
        "name": "Steuervertretung Muster GmbH",
        "vatId": "DE987654321",
        "address": {"city": "Köln", "country": "DE"},
    },
    "payment": {
        "meansCode": "58",
        "iban": "DE17100500000123456789",
        "additionalAccounts": [
            {
                "iban": "DE02120300000000202051",
                "accountName": "Beispiel Factoring GmbH",
                "bic": "BELADEBEXXX",
            }
        ],
    },
    "vatBreakdown": [{"category": "S", "rate": 19, "vatAmount": "558.60"}],
    "lines": [software],
}

# EN 16931 asks for no payment (an invoice already settled) and of an address only
# its country.
settled: InvoiceInput = {
    "invoiceNumber": "RE-2026-9002",
    "issueDate": "2026-12-17",
    "currency": "EUR",
    "seller": {"name": "Muster Software GmbH", "address": {"country": "DE"}},
    "buyer": {"name": "Beispiel Handel AG", "address": {"country": "DE"}},
    "lines": [software],
}
no_address_country: PartyInput = {"name": "Beispiel Handel AG", "address": {"city": "Hamburg"}}  # type: ignore[typeddict-item]
code_alone: InvoiceInput = {**carried, "notes": [{"subjectCode": "AAI"}]}  # type: ignore[typeddict-item]
nameless_payee: InvoiceInput = {**carried, "payee": {"identifier": "4000001000012"}}  # type: ignore[typeddict-item]
no_representative_vat: InvoiceInput = {
    **carried,
    "taxRepresentative": {"name": "S", "address": {"country": "DE"}},  # type: ignore[typeddict-item]
}
no_iban: InvoiceInput = {
    **carried,
    "payment": {"meansCode": "58", "additionalAccounts": [{"bic": "BELADEBEXXX"}]},  # type: ignore[typeddict-item]
}
schemeless: LineInput = {**software, "classifications": [{"code": "8471"}]}  # type: ignore[typeddict-item]
groupless: InvoiceInput = {**carried, "vatBreakdown": [{"vatAmount": 1}]}  # type: ignore[typeddict-item]
unknown_group: InvoiceInput = {
    **carried,
    "vatBreakdown": [{"category": "X", "rate": 19, "vatAmount": 1}],  # type: ignore[typeddict-item]
}


# The same terms as a parse result reads them: absent where the document has none.


def read_carried(result: ParseResult) -> None:
    invoice = result["invoice"]
    notes: Optional[List[ParsedNote]] = invoice.get("notes")
    subject: Optional[str] = notes[0].get("subjectCode") if notes else None
    sales_order: Optional[str] = invoice.get("salesOrderReference")
    accounting: Optional[str] = invoice.get("buyerAccountingReference")
    payee = invoice.get("payee")
    payee_name: Optional[str] = payee["name"] if payee else None
    representative: Optional[ParsedTaxRepresentative] = invoice.get("taxRepresentative")
    representative_city: Optional[str] = (
        representative["address"]["city"] if representative else None
    )
    seller = invoice["seller"]
    further = seller.get("additionalIdentifiers") if seller else None
    further_id: Optional[str] = further[0]["id"] if further else None
    address = seller["address"] if seller else None
    line2: Optional[str] = address.get("line2") if address else None
    payment = invoice["payment"]
    accounts = payment.get("additionalAccounts") if payment else None
    further_iban: Optional[str] = accounts[0]["iban"] if accounts else None
    line = invoice["lines"][0]
    origin: Optional[str] = line.get("originCountry")
    classifications = line.get("classifications")
    class_scheme: Optional[str] = classifications[0]["scheme"] if classifications else None
    attributes = line.get("attributes")
    attribute: Optional[str] = attributes[0]["value"] if attributes else None
    line_net: Optional[float] = line.get("netAmount")
    numeric_note: Optional[int] = notes[0]["text"] if notes else None  # type: ignore[assignment]
    print(
        subject,
        sales_order,
        accounting,
        payee_name,
        representative_city,
        further_id,
        line2,
        further_iban,
        origin,
        class_scheme,
        attribute,
        line_net,
        numeric_note,
    )


# The words are the service's: a typo in a Literal is an editor's red line.
words = get_args(Profile)


# Peppol BIS Billing 3.0: a profile, a rule set, the next release beside a
# verdict and a generation, and the Peppol texts of a rule.

peppol: Profile = "peppol"
client.validate(b"<Invoice/>", rules="peppol")
client.validate(b"<Invoice/>", rules="belgium")  # type: ignore[arg-type]  # the French or the Peppol rules
client.explain_rule("PEPPOL-EN16931-R010", rules="peppol")
client.explain_rule("BR-FR-05", rules="france")  # type: ignore[arg-type]  # only the Peppol texts by name


def read_peppol(verdict: ValidationResult, generated: GeneratedInvoice, rule: RuleInfo) -> None:
    next_of_verdict: Optional[NextRelease] = verdict.get("nextRelease")
    later_codes: List[str] = [finding["code"] for finding in verdict["nextRelease"]["findings"]]
    next_of_generation: Optional[GeneratedNextRelease] = generated["nextRelease"]
    answered_by: Optional[str] = rule.get("rules")
    print(next_of_verdict, later_codes, next_of_generation, answered_by)
