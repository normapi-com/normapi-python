"""Invoices for France. Ported from france.test.mjs: the parse answers are the real
ones of the sample library, changed only where a French invoice differs (the
profile the service names, the ``france`` object, the identifier schemes and the
tax currency).
"""

from __future__ import annotations

import copy
import json
from typing import Any, Callable, Dict, Optional

import httpx
import pytest

import normapi
from normapi import InvoiceInput, NormapiError

from .conftest import (
    MakeClient,
    Network,
    document_response,
    json_response,
    load_parse_responses,
)

RESPONSES = load_parse_responses()
CARD = "21-kartenzahlung-cii"

Change = Callable[[Dict[str, Any]], None]


def altered(response: Dict[str, Any], change: Change) -> Dict[str, Any]:
    duplicate = copy.deepcopy(response)
    change(duplicate)
    return duplicate


# What a parse answer holds for a French invoice: the `france` object as the service reads it.
READ_FRANCE: Dict[str, Any] = {
    "recipient": "public",
    "operation": "services",
    "stage": "standard",
    "vatOnDebits": True,
    "vatFranchise": False,
    "discountTerms": "Pas d'escompte pour paiement anticipé",
    "latePenalty": "Trois fois le taux d’intérêt légal",
    "recoveryFee": "Indemnité forfaitaire pour frais de recouvrement : 40 EUR",
    "serviceCode": "SERV-ACHATS",
    "singleTaxablePerson": {
        "memberId": "123456789",
        "name": "Groupe Exemple",
        "vatId": "FR37200000008",
        "address": {
            "street": "1 rue du Port",
            "city": "Lyon",
            "postcode": "69002",
            "country": "FR",
        },
    },
}


def french_answer(change: Optional[Change] = None) -> Dict[str, Any]:
    """The sample library's card payment, as the service would read it were it a French invoice."""

    def make_french(answer: Dict[str, Any]) -> None:
        answer["profile"] = "france"
        answer["invoice"]["taxCurrency"] = "EUR"
        answer["invoice"]["vatTotalInTaxCurrency"] = 46.8
        answer["invoice"]["seller"]["identifierScheme"] = "0009"
        answer["invoice"]["buyer"]["identifierScheme"] = "0009"
        answer["invoice"]["france"] = copy.deepcopy(READ_FRANCE)
        if change is not None:
            change(answer)

    return altered(RESPONSES[CARD], make_french)


# A French request: a seller in Lyon, a business buyer, an invoice in dollars with the VAT in euros.
REQUEST: InvoiceInput = {
    "invoiceNumber": "FA-2026-0042",
    "issueDate": "2026-11-12",
    "dueDate": "2026-12-12",
    "currency": "USD",
    "taxCurrency": "EUR",
    "vatTotalInTaxCurrency": "46.80",
    "seller": {
        "name": "Atelier Exemple SAS",
        "identifier": "12345678900019",
        "identifierScheme": "0009",
        "vatId": "FR40123456789",
        "registrationId": "123456789",
        "registrationIdScheme": "0002",
        "address": {
            "street": "12 rue de la République",
            "city": "Lyon",
            "postcode": "69002",
            "country": "FR",
        },
    },
    "buyer": {
        "name": "Boulangerie Modèle SARL",
        "registrationId": "987654321",
        "registrationIdScheme": "0002",
        "address": {"city": "Villeurbanne", "postcode": "69100", "country": "FR"},
    },
    "payment": {"meansCode": "58", "iban": "FR7630006000011234567890189"},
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
    "france": {
        "recipient": "business",
        "operation": "services",
        "stage": "standard",
        "vatOnDebits": True,
        "discountTerms": "Pas d’escompte",
        "singleTaxablePerson": {
            "memberId": "123456789",
            "name": "Groupe Exemple",
            "vatId": "FR37200000008",
            "address": {"city": "Lyon", "postcode": "69002", "country": "FR"},
        },
        "billingAddress": {
            "street": "3 quai des Chartrons",
            "city": "Bordeaux",
            "postcode": "33000",
            "country": "FR",
        },
    },
}


def parsed(make_client: MakeClient, body: Dict[str, Any]) -> Dict[str, Any]:
    result = make_client(Network(json_response(body))).parse("<Invoice/>")
    return dict(result)


class TestProfileFranceInAParseResult:
    def test_accepts_france_in_a_parse_result(self, make_client: MakeClient) -> None:
        body = french_answer()

        result = make_client(Network(json_response(body))).parse("<Invoice/>")

        assert result["profile"] == "france"
        assert result == {**body, "validation": None}
        france = result["invoice"].get("france")
        assert france is not None
        assert france.get("recipient") == "public"
        assert france.get("operation") == "services"
        assert france.get("stage") == "standard"
        assert france.get("vatOnDebits") is True
        assert france.get("serviceCode") == "SERV-ACHATS"
        person = france.get("singleTaxablePerson")
        assert person is not None
        assert person.get("memberId") == "123456789"
        address = person.get("address")
        assert address is not None
        assert address.get("city") == "Lyon"
        seller = result["invoice"]["seller"]
        assert seller is not None
        assert seller.get("identifierScheme") == "0009"

    def test_leaves_the_france_object_off_the_answer_for_a_german_invoice_as_it_is(
        self, make_client: MakeClient
    ) -> None:
        result = parsed(make_client, RESPONSES[CARD])

        assert "france" not in result["invoice"]
        assert "taxCurrency" not in result["invoice"]
        assert result["profile"] == "xrechnung"

    def test_keeps_what_it_does_not_know_as_is(self, make_client: MakeClient) -> None:
        # What a later service might send: values of the closed lists this version
        # has not met, in an object that has neither flag, and a field of its own.
        later = {
            "recipient": "marketplace",
            "operation": "rental",
            "stage": "partial",
            "channel": "web",
        }
        body = french_answer(lambda answer: answer["invoice"].update(france=copy.deepcopy(later)))

        result = parsed(make_client, body)

        france = result["invoice"]["france"]
        assert france["recipient"] == "marketplace"
        assert france["operation"] == "rental"
        assert france["stage"] == "partial"
        assert france == later

    def test_tolerates_a_partial_france(self, make_client: MakeClient) -> None:
        def partial(answer: Dict[str, Any]) -> None:
            answer["invoice"]["france"] = {
                "recipient": "business",  # a known value survives
                "operation": "rental",  # an unknown one passes through
                "stage": None,
                "vatOnDebits": True,
                # vatFranchise is missing
                "discountTerms": None,
                "latePenalty": None,
                "recoveryFee": None,
                "serviceCode": None,
                "singleTaxablePerson": {
                    "name": "Groupe Exemple",
                    "memberId": None,
                    "address": {"city": "Lyon"},
                },
                "billingAddress": None,
                "marketplaceOrderId": "MP-4711",  # a field of a later service
            }
            answer["invoice"]["seller"]["identifierScheme"] = None
            answer["invoice"]["buyer"]["identifierScheme"] = "0009"
            answer["invoice"]["taxCurrency"] = None
            answer["invoice"]["vatTotalInTaxCurrency"] = None

        body = french_answer(partial)

        result = parsed(make_client, body)

        invoice = result["invoice"]
        assert result["profile"] == "france"
        assert invoice["france"]["recipient"] == "business"
        assert invoice["france"]["operation"] == "rental"
        assert invoice["france"]["stage"] is None
        assert invoice["france"]["vatOnDebits"] is True
        assert "vatFranchise" not in invoice["france"]
        assert invoice["france"]["serviceCode"] is None
        assert invoice["france"]["singleTaxablePerson"]["name"] == "Groupe Exemple"
        assert invoice["france"]["singleTaxablePerson"]["memberId"] is None
        assert invoice["france"]["singleTaxablePerson"]["address"]["city"] == "Lyon"
        assert invoice["france"]["billingAddress"] is None
        assert invoice["seller"]["identifierScheme"] is None
        assert invoice["buyer"]["identifierScheme"] == "0009"
        assert invoice["taxCurrency"] is None
        assert invoice["vatTotalInTaxCurrency"] is None
        # Nothing read is changed, and nothing the service sent is dropped.
        assert result == {**body, "validation": None}

    def test_reads_a_france_that_is_null_as_it_came(self, make_client: MakeClient) -> None:
        def nothing(answer: Dict[str, Any]) -> None:
            answer["profile"] = None
            answer["invoice"]["france"] = None

        body = french_answer(nothing)

        result = parsed(make_client, body)

        assert result["invoice"]["france"] is None
        assert result["invoice"]["invoiceNumber"] == body["invoice"]["invoiceNumber"]

    @pytest.mark.parametrize(
        ("name", "change", "check"),
        [
            (
                "a france that is text",
                lambda a: a["invoice"].update(france="france"),
                lambda r: "france" not in r["invoice"],
            ),
            (
                "a france that is a list",
                lambda a: a["invoice"].update(france=["business"]),
                lambda r: "france" not in r["invoice"],
            ),
            (
                "a recipient that is no text",
                lambda a: a["invoice"]["france"].update(recipient=3),
                lambda r: (
                    "recipient" not in r["invoice"]["france"]
                    and r["invoice"]["france"]["operation"] == "services"
                ),
            ),
            (
                "a flag that is text",
                lambda a: a["invoice"]["france"].update(vatOnDebits="true"),
                lambda r: (
                    "vatOnDebits" not in r["invoice"]["france"]
                    and r["invoice"]["france"]["vatFranchise"] is False
                ),
            ),
            (
                "a service code that is a number",
                lambda a: a["invoice"]["france"].update(serviceCode=12),
                lambda r: "serviceCode" not in r["invoice"]["france"],
            ),
            (
                "a single taxable person that is text",
                lambda a: a["invoice"]["france"].update(singleTaxablePerson="Groupe Exemple"),
                lambda r: "singleTaxablePerson" not in r["invoice"]["france"],
            ),
            (
                "a single taxable person whose name is a number",
                lambda a: a["invoice"]["france"]["singleTaxablePerson"].update(name=5),
                lambda r: (
                    "singleTaxablePerson" not in r["invoice"]["france"]
                    and r["invoice"]["france"]["serviceCode"] == "SERV-ACHATS"
                ),
            ),
            (
                "a billing address that is a number",
                lambda a: a["invoice"]["france"].update(billingAddress=5),
                lambda r: "billingAddress" not in r["invoice"]["france"],
            ),
            (
                "an identifier scheme that is a number",
                lambda a: a["invoice"]["seller"].update(identifierScheme=9),
                lambda r: (
                    "identifierScheme" not in r["invoice"]["seller"]
                    and r["invoice"]["buyer"]["identifierScheme"] == "0009"
                ),
            ),
            (
                "a tax currency that is a number",
                lambda a: a["invoice"].update(taxCurrency=978),
                lambda r: "taxCurrency" not in r["invoice"],
            ),
            (
                "a VAT total in the tax currency that is text",
                lambda a: a["invoice"].update(vatTotalInTaxCurrency="46.80"),
                lambda r: "vatTotalInTaxCurrency" not in r["invoice"],
            ),
            (
                "a VAT total in the tax currency that is a flag",
                lambda a: a["invoice"].update(vatTotalInTaxCurrency=True),
                lambda r: "vatTotalInTaxCurrency" not in r["invoice"],
            ),
        ],
    )
    def test_reads_what_it_can_of_a_france_of_the_wrong_type_and_never_refuses_the_result(
        self,
        make_client: MakeClient,
        name: str,
        change: Change,
        check: Callable[[Dict[str, Any]], bool],
    ) -> None:
        result = parsed(make_client, french_answer(change))

        assert result["profile"] == "france", name
        assert result["invoice"]["invoiceNumber"] == RESPONSES[CARD]["invoice"]["invoiceNumber"]
        assert check(result), name

    def test_still_refuses_an_invoice_whose_own_fields_are_of_another_shape(
        self, make_client: MakeClient
    ) -> None:
        body = french_answer(lambda a: a["invoice"]["lines"][0].update(unitPrice="95.00"))

        with pytest.raises(NormapiError):
            make_client(Network(json_response(body))).parse("<Invoice/>")


class TestTheProfileOfAParseResult:
    def test_tolerates_a_profile_it_does_not_know(self, make_client: MakeClient) -> None:
        body = altered(RESPONSES[CARD], lambda a: a.update(profile="austria"))

        result = parsed(make_client, body)

        assert result["profile"] is None
        assert result == {**body, "profile": None, "validation": None}

    @pytest.mark.parametrize("profile", ["xrechnung", "en16931", "france", None])
    def test_names_the_three_profiles_it_knows_and_none_for_a_declaration_without_one(
        self, make_client: MakeClient, profile: Optional[str]
    ) -> None:
        body = altered(RESPONSES[CARD], lambda a: a.update(profile=profile))

        assert parsed(make_client, body)["profile"] == profile

    @pytest.mark.parametrize("profile", [1, True, {}, []])
    def test_still_refuses_a_profile_that_is_no_text(
        self, make_client: MakeClient, profile: object
    ) -> None:
        body = altered(RESPONSES[CARD], lambda a: a.update(profile=profile))

        with pytest.raises(NormapiError):
            make_client(Network(json_response(body))).parse("<Invoice/>")

    def test_still_refuses_an_answer_that_lacks_the_profile(self, make_client: MakeClient) -> None:
        body = altered(RESPONSES[CARD], lambda a: a.pop("profile"))

        with pytest.raises(NormapiError):
            make_client(Network(json_response(body))).parse("<Invoice/>")

    def test_sends_a_french_invoice_back_to_generation_as_it_came_under_the_profile_it_names(
        self, make_client: MakeClient
    ) -> None:
        read = make_client(Network(json_response(french_answer()))).parse("<Invoice/>")
        generating = Network(document_response("<Invoice/>"))

        make_client(generating).generate_invoice(
            read["invoice"], syntax="cii", profile=read["profile"]
        )

        assert generating.urls[0] == "https://api.normapi.de/v1/invoices?syntax=cii&profile=france"
        assert json.loads(generating.first.content) == read["invoice"]


class TestGeneratingAFrenchInvoice:
    def test_sends_the_france_object(self, make_client: MakeClient) -> None:
        network = Network(document_response(headers={"X-Normapi-Scenario": "EN16931 (CII)"}))

        make_client(network).generate_invoice(REQUEST, syntax="cii", profile="france")

        assert network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=cii&profile=france"
        assert json.loads(network.first.content) == REQUEST

    def test_sends_the_france_object_with_a_zugferd_pdf_too(self) -> None:
        network = Network(document_response(b"%PDF"))

        normapi.generate_invoice_pdf(
            REQUEST, profile="france", http_client=httpx.Client(transport=network.transport)
        )

        assert network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=france"
        assert json.loads(network.first.content) == REQUEST

    def test_sends_pdf_language(self, make_client: MakeClient) -> None:
        network = Network(document_response(b"%PDF"))
        client = make_client(network)

        client.generate_invoice_pdf(REQUEST, profile="france", pdf_language="de")
        client.generate_invoice_pdf(REQUEST, profile="france", pdf_language="fr", letterhead="none")
        client.generate_invoice_pdf(REQUEST, profile="france")
        client.generate_invoice_pdf(REQUEST, pdf_language="fr")
        client.generate_invoice_pdf(REQUEST, profile="en16931", pdf_language="en")

        assert network.urls == [
            "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=france&pdfLanguage=de",
            "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=france&letterhead=none"
            "&pdfLanguage=fr",
            "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=france",
            "https://api.normapi.de/v1/invoices?syntax=zugferd&pdfLanguage=fr",
            "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=en16931&pdfLanguage=en",
        ]

    def test_sends_pdf_language_with_the_xml_too_and_reports_it_where_the_service_ignored_it(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response(headers={"X-Normapi-Ignored-Fields": "pdfLanguage"}))

        result = make_client(network).generate_invoice(
            REQUEST, syntax="ubl", profile="france", pdf_language="fr"
        )

        assert network.urls[0] == (
            "https://api.normapi.de/v1/invoices?syntax=ubl&profile=france&pdfLanguage=fr"
        )
        assert result["ignoredFields"] == ["pdfLanguage"]

    def test_sends_pdf_language_en_in_every_place_it_can_go(self, make_client: MakeClient) -> None:
        network = Network(document_response(b"%PDF"))
        client = make_client(network)

        client.generate_invoice(REQUEST, pdf_language="en")
        client.generate_invoice_pdf(REQUEST, pdf_language="en")

        assert network.urls == [
            "https://api.normapi.de/v1/invoices?pdfLanguage=en",
            "https://api.normapi.de/v1/invoices?syntax=zugferd&pdfLanguage=en",
        ]


class TestTheGeneralFieldsOfAParseResult:
    def test_reads_the_general_tax_currency_fields(self, make_client: MakeClient) -> None:
        def general(answer: Dict[str, Any]) -> None:
            answer["invoice"]["currency"] = "USD"
            answer["invoice"]["taxCurrency"] = "EUR"
            answer["invoice"]["vatTotalInTaxCurrency"] = 46.8
            answer["invoice"]["seller"]["identifierScheme"] = "0160"
            answer["stated"]["vatAccountingCurrency"] = "EUR"
            answer["stated"]["vatTotalInAccountingCurrency"] = "46.80"

        body = altered(RESPONSES[CARD], general)

        result = parsed(make_client, body)

        invoice = result["invoice"]
        assert result["profile"] == "xrechnung"
        assert invoice["taxCurrency"] == "EUR"
        assert invoice["vatTotalInTaxCurrency"] == 46.8
        assert invoice["seller"]["identifierScheme"] == "0160"
        assert invoice["buyer"].get("identifierScheme") is None
        assert "france" not in invoice
        assert result["stated"]["vatTotalInAccountingCurrency"] == "46.80"
        assert result == {**body, "validation": None}


def test_the_closed_lists_of_the_france_input_are_exactly_the_ones_the_service_names() -> None:
    """The three literal types spell what the service takes (a typo would be a 400)."""
    from typing import get_args

    assert get_args(normapi.FranceRecipient) == ("business", "abroad", "consumer", "public")
    assert get_args(normapi.FranceOperation) == ("goods", "services", "mixed")
    assert get_args(normapi.FranceStage) == ("standard", "paid", "final")
    assert get_args(normapi.Profile) == ("xrechnung", "en16931", "france", "peppol")
    assert get_args(normapi.PdfLanguage) == ("de", "en", "fr")
