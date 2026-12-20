"""Reading invoices. Ported from parse.test.mjs: the bodies the network answers
with are real responses of ``POST /v1/parse``, captured from the service (the
fixture file is the TypeScript client's own), so the shape checked here is the one
it sends.
"""

from __future__ import annotations

import copy
import json
from typing import Any, Callable, Dict

import httpx
import pytest

import normapi
from normapi import NormapiError

from .conftest import MakeClient, Network, document_response, json_response, load_parse_responses

RESPONSES = load_parse_responses()


def altered(response: Dict[str, Any], change: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    """A deep copy with one change, for the shapes the service must never send."""
    duplicate = copy.deepcopy(response)
    change(duplicate)
    return duplicate


@pytest.mark.parametrize("name", sorted(RESPONSES))
def test_accepts_every_real_response_unchanged(make_client: MakeClient, name: str) -> None:
    network = Network(json_response(RESPONSES[name]))

    result = make_client(network).parse("<Invoice/>")

    assert result == RESPONSES[name]


def test_posts_the_document_and_asks_for_no_verdict_unless_told_to(
    make_client: MakeClient,
) -> None:
    network = Network(json_response(RESPONSES["21-kartenzahlung-cii"]))

    result = make_client(network, language="de").parse("<Invoice/>")

    assert network.urls[0] == "https://api.normapi.de/v1/parse"
    assert network.first.method == "POST"
    assert network.first.content == b"<Invoice/>"
    assert network.first.headers["Content-Type"] == "application/xml"
    assert network.first.headers["Accept-Language"] == "de"
    assert result["validation"] is None
    payment = result["invoice"]["payment"]
    assert payment is not None
    card = payment["card"]
    assert card is not None
    assert card["number"] == "4821"
    assert card["network"] is None


def test_asks_for_the_verdict_on_request_and_reads_it_as_validate_would() -> None:
    network = Network(json_response(RESPONSES["kosit-ubl-validate"]))

    result = normapi.parse(
        b"<Invoice/>", validate=True, http_client=httpx.Client(transport=network.transport)
    )

    assert network.urls[0] == "https://api.normapi.de/v1/parse?validate=true"
    validation = result["validation"]
    assert validation is not None
    assert validation["acceptable"] is True
    assert validation["findings"][0]["code"] == "BR-DE-TMP-32"
    assert [entry["count"] for entry in result["notMapped"]] == [1, 1]


def test_validate_false_asks_for_no_verdict(make_client: MakeClient) -> None:
    network = Network(json_response(RESPONSES["21-kartenzahlung-cii"]))

    make_client(network).parse("<Invoice/>", validate=False)

    assert network.urls[0] == "https://api.normapi.de/v1/parse"


def test_keeps_the_stated_amounts_as_the_document_wrote_them(make_client: MakeClient) -> None:
    network = Network(json_response(RESPONSES["24-rechnungsrabatt-cii"]))

    parsed = make_client(network).parse("<Invoice/>")

    assert isinstance(parsed["stated"]["grossTotal"], str)
    assert len(parsed["stated"]["allowances"]) == len(parsed["invoice"]["allowances"])
    assert len(parsed["stated"]["lines"]) == len(parsed["invoice"]["lines"])


def test_says_which_file_of_a_pdf_it_read(make_client: MakeClient) -> None:
    network = Network(json_response(RESPONSES["zugferd-01"]))

    parsed = make_client(network).parse(b"\x25")

    assert parsed["source"] == {"kind": "pdf", "attachment": "xrechnung.xml"}
    assert parsed["syntax"] == "cii"
    assert network.first.content == b"\x25"


def test_sends_a_parsed_invoice_back_to_generation_as_it_came(make_client: MakeClient) -> None:
    parsed_network = Network(json_response(RESPONSES["33-innergemeinschaftliche-lieferung-cii"]))
    parsed = make_client(parsed_network).parse("<Invoice/>")
    generating = Network(document_response("<Invoice/>"))

    make_client(generating).generate_invoice(
        parsed["invoice"], syntax="cii", profile=parsed["profile"]
    )

    assert generating.urls[0] == "https://api.normapi.de/v1/invoices?syntax=cii&profile=xrechnung"
    assert json.loads(generating.first.content) == parsed["invoice"]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda r: r["invoice"]["lines"][0].update(unitPrice="95.00"), id="an amount as a string"
        ),
        pytest.param(
            lambda r: r["invoice"]["seller"]["address"].pop("country"), id="a missing field"
        ),
        pytest.param(
            lambda r: r["stated"].update(grossTotal=336.9), id="a stated amount as a number"
        ),
        pytest.param(lambda r: r.update(syntax="zugferd"), id="an unknown syntax"),
        pytest.param(lambda r: r.update(documentKind="receipt"), id="an unknown document kind"),
        pytest.param(lambda r: r.pop("source"), id="no source"),
        pytest.param(lambda r: r.pop("specificationId"), id="no specification id"),
        pytest.param(lambda r: r.update(invoice=[]), id="an invoice that is a list"),
        pytest.param(lambda r: r["invoice"].update(prepaidAmount=True), id="a flag as an amount"),
        pytest.param(lambda r: r["invoice"].pop("lines"), id="no lines"),
    ],
)
def test_refuses_a_response_of_another_shape_rather_than_guess(
    make_client: MakeClient, change: Callable[[Dict[str, Any]], None]
) -> None:
    network = Network(json_response(altered(RESPONSES["21-kartenzahlung-cii"], change)))

    with pytest.raises(NormapiError, match="unexpected response shape from the parse service"):
        make_client(network).parse("<Invoice/>")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda r: r["notMapped"][0].update(count=1.5), id="a count that is no integer"
        ),
        pytest.param(
            lambda r: r["validation"].update(acceptable="yes"), id="a verdict of another shape"
        ),
    ],
)
def test_refuses_a_verdict_or_a_count_of_another_shape(
    make_client: MakeClient, change: Callable[[Dict[str, Any]], None]
) -> None:
    network = Network(json_response(altered(RESPONSES["kosit-ubl-validate"], change)))

    with pytest.raises(NormapiError):
        make_client(network).parse("<Invoice/>")


def test_reads_a_count_written_as_a_whole_number_with_a_decimal_point(
    make_client: MakeClient,
) -> None:
    body = altered(RESPONSES["kosit-ubl-validate"], lambda r: r["notMapped"][0].update(count=2.0))

    parsed = make_client(Network(json_response(body))).parse("<Invoice/>")

    assert parsed["notMapped"][0]["count"] == 2


def test_tolerates_a_field_it_does_not_know(make_client: MakeClient) -> None:
    body = altered(
        RESPONSES["21-kartenzahlung-cii"],
        lambda r: r["invoice"]["lines"][0].update(somethingNew="later"),
    )

    result = make_client(Network(json_response(body))).parse("<Invoice/>")

    assert result["invoice"]["lines"][0]["name"] == body["invoice"]["lines"][0]["name"]
    assert result["invoice"]["lines"][0]["somethingNew"] == "later"  # type: ignore[typeddict-item]


def test_reads_the_terms_generation_carries_since_0_13(make_client: MakeClient) -> None:
    network = Network(json_response(RESPONSES["carried-fields-ubl"]))

    parsed = make_client(network).parse("<Invoice/>")

    invoice = parsed["invoice"]
    assert (invoice["note"] or "").startswith("Fiktive Beispielrechnung")
    assert [note.get("subjectCode") for note in invoice.get("notes") or []] == ["AAI", "REG"]
    assert invoice.get("salesOrderReference") == "AB-4711"
    assert invoice.get("tenderReference") == "LOS-3"
    assert invoice.get("invoicedObject") == "ZAEHLER-0815"
    assert invoice.get("invoicedObjectScheme") == "AAA"
    assert invoice.get("buyerAccountingReference") == "KST-4711"
    assert invoice.get("payee") == {
        "name": "Beispiel Factoring GmbH",
        "identifier": "4000001000012",
        "identifierScheme": "0088",
        "registrationId": "HRB 98765",
    }
    representative = invoice.get("taxRepresentative")
    assert representative is not None
    assert representative["vatId"] == "DE987654321"
    assert representative["address"]["city"] == "Köln"
    seller = invoice["seller"]
    assert seller is not None
    assert seller.get("additionalIdentifiers") == [{"id": "123456789", "scheme": "0060"}]
    address = seller["address"]
    assert address is not None
    assert address.get("line2") == "Hinterhaus, 2. OG"
    assert address.get("line3") == "Zugang über den Hof"
    assert address.get("countrySubdivision") == "Berlin"
    payment = invoice["payment"]
    assert payment is not None
    assert payment.get("additionalAccounts") == [
        {"iban": "DE02120300000000202051", "accountName": "Beispiel Factoring GmbH"}
    ]
    line = invoice["lines"][0]
    assert line.get("attributes") == [{"name": "Abrechnung", "value": "nach Aufwand"}]
    assert line.get("originCountry") == "DE"
    assert line.get("classifications") == [
        {"code": "81111500", "scheme": "TST", "version": "19.0501"}
    ]
    # The stated line net stays with the stated amounts: generation would compute it.
    assert "netAmount" not in line
    assert parsed["notMapped"] == []


def _wrong_types(r: Dict[str, Any]) -> None:
    invoice = r["invoice"]
    invoice["notes"] = "AAI"
    invoice["salesOrderReference"] = 4711
    invoice["payee"] = "Beispiel Factoring GmbH"
    invoice["taxRepresentative"] = {"name": "Steuervertretung Muster GmbH"}
    invoice["seller"]["additionalIdentifiers"] = [{"id": 123456789}]
    invoice["seller"]["address"]["line2"] = 2
    invoice["payment"]["additionalAccounts"] = {}
    line = invoice["lines"][0]
    line["attributes"] = "nach Aufwand"
    line["classifications"] = [{"code": "81111500"}]
    line["originCountry"] = 49
    line["netAmount"] = "2280.00"


def test_reads_a_later_term_of_the_wrong_type_as_absent_and_the_rest_as_ever(
    make_client: MakeClient,
) -> None:
    body = altered(RESPONSES["carried-fields-ubl"], _wrong_types)

    invoice = make_client(Network(json_response(body))).parse("<Invoice/>")["invoice"]

    for field in ("notes", "salesOrderReference", "payee", "taxRepresentative"):
        assert field not in invoice, field
    seller = invoice["seller"]
    assert seller is not None
    assert "additionalIdentifiers" not in seller
    address = seller["address"]
    assert address is not None
    assert "line2" not in address
    assert address.get("line3") == "Zugang über den Hof"
    payment = invoice["payment"]
    assert payment is not None
    assert "additionalAccounts" not in payment
    for field in ("attributes", "classifications", "originCountry", "netAmount"):
        assert field not in invoice["lines"][0], field
    assert invoice.get("tenderReference") == "LOS-3"
    assert invoice["lines"][0]["name"] == "Softwareentwicklung ERP-Schnittstelle"


def _wrong_address_lines(r: Dict[str, Any]) -> None:
    r["invoice"]["taxRepresentative"]["address"]["countrySubdivision"] = ["NRW"]
    r["invoice"]["deliverTo"] = {
        "name": "Lager Nord",
        "locationId": None,
        "locationIdScheme": None,
        "address": {
            "street": None,
            "city": "Kiel",
            "postcode": "24103",
            "country": "DE",
            "line3": 3,
        },
    }


def test_reads_an_address_line_of_the_wrong_type_as_absent_wherever_the_address_is(
    make_client: MakeClient,
) -> None:
    body = altered(RESPONSES["carried-fields-ubl"], _wrong_address_lines)

    invoice = make_client(Network(json_response(body))).parse("<Invoice/>")["invoice"]

    representative = invoice.get("taxRepresentative")
    assert representative is not None
    assert representative["name"] == "Steuervertretung Muster GmbH"
    assert "countrySubdivision" not in representative["address"]
    deliver_to = invoice["deliverTo"]
    assert deliver_to is not None
    delivery_address = deliver_to["address"]
    assert delivery_address is not None
    assert delivery_address["city"] == "Kiel"
    assert "line3" not in delivery_address


def test_passes_on_why_a_document_is_no_invoice(make_client: MakeClient) -> None:
    network = Network(
        json_response(
            {
                "type": "https://normapi.de/problems/invalid-document",
                "title": "Document could not be processed",
                "status": 422,
                "detail": (
                    "The root element is project (http://maven.apache.org/POM/4.0.0). An e-invoice "
                    "is a UBL Invoice, a UBL CreditNote or a CII CrossIndustryInvoice."
                ),
            },
            422,
        )
    )

    with pytest.raises(NormapiError) as caught:
        make_client(network).parse("<project/>")

    assert caught.value.status == 422
    assert "root element is project" in caught.value.detail


def test_accepts_a_document_as_text_bytes_bytearray_or_memoryview(make_client: MakeClient) -> None:
    network = Network(json_response(RESPONSES["21-kartenzahlung-cii"]))
    client = make_client(network)

    client.parse("<I/>ä")
    client.parse(b"<I/>")
    client.parse(bytearray(b"<I/>"))
    client.parse(memoryview(b"<I/>"))

    assert [request.content for request in network.requests] == [
        "<I/>ä".encode(),
        b"<I/>",
        b"<I/>",
        b"<I/>",
    ]
