"""The check report and the plain words on a finding. Ported from the TypeScript
client's report.test.mjs; each test runs against the sync and the async client.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import httpx
import pytest

import normapi
from normapi import NormapiError, RateLimitError

from .conftest import MakeClient, Network, Responder, document_response, json_response

PDF = b"%PDF-\xff"

HEADERS = {
    "Content-Type": "application/pdf",
    "X-Normapi-Acceptable": "false",
    "X-Normapi-Ruleset": "v2026-08-31",
}


def report(headers: Optional[Dict[str, str]] = None, content: bytes = PDF) -> Responder:
    return document_response(content, headers={**HEADERS, **(headers or {})})


class TestValidateReport:
    def test_returns_the_pdf_the_verdict_and_the_rule_set(self, make_client: MakeClient) -> None:
        network = Network(report())

        answer = make_client(network).validate_report("<Invoice/>")

        assert answer == {"pdf": PDF, "acceptable": False, "rulesetVersion": "v2026-08-31"}
        assert network.urls == ["https://api.normapi.de/v1/validate/report"]
        assert network.first.method == "POST"
        assert network.first.content == b"<Invoice/>"

    def test_reads_a_document_no_rules_judged_as_neither_accepted_nor_refused(
        self, make_client: MakeClient
    ) -> None:
        accepted = Network(report({"X-Normapi-Acceptable": "true"}))
        unchecked = Network(report({"X-Normapi-Acceptable": "unchecked"}))

        assert make_client(accepted).validate_report("<a/>")["acceptable"] is True
        assert make_client(unchecked).validate_report("<a/>")["acceptable"] is None

    def test_writes_in_the_language_of_whoever_reads_it(self, make_client: MakeClient) -> None:
        network = Network(report())
        client = make_client(network, language="de")

        client.validate_report("<a/>")
        client.validate_report("<a/>", language="fr")
        normapi.validate_report(
            "<a/>", language="en", http_client=httpx.Client(transport=network.transport)
        )

        assert [request.headers["Accept-Language"] for request in network.requests] == [
            "de",
            "fr",
            "en",
        ]

    def test_passes_the_rules_the_pdf_check_the_customer_and_a_name_in_any_script(
        self, make_client: MakeClient
    ) -> None:
        network = Network(report())

        make_client(network, api_key="k", customer="t-1").validate_report(
            PDF,
            rules="france",
            pdf="check",
            customer="t-9",
            document_name="Müller Łódź.pdf",
        )

        assert network.urls == ["https://api.normapi.de/v1/validate/report?rules=france&pdf=check"]
        headers = network.first.headers
        assert headers["X-Document-Name"] == "M%C3%BCller%20%C5%81%C3%B3d%C5%BA.pdf"
        assert headers["X-Normapi-Customer"] == "t-9"
        assert headers["Authorization"] == "Bearer k"

    def test_sends_a_file_name_with_a_broken_character(self, make_client: MakeClient) -> None:
        """What ``os.fsdecode`` makes of a file name that is no UTF-8."""
        network = Network(report())

        make_client(network).validate_report("<a/>", document_name="a\udce4.xml")

        assert network.first.headers["X-Document-Name"] == "a_.xml"

    def test_raises_the_errors_validate_raises(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "slow down"}, 429, {"Retry-After": "7"}))

        with pytest.raises(RateLimitError) as caught:
            make_client(network).validate_report("<a/>")

        assert caught.value.retry_after_seconds == 7

    @pytest.mark.parametrize(
        "headers", [{"Content-Type": "text/html"}, {"X-Normapi-Acceptable": "maybe"}]
    )
    def test_refuses_an_answer_that_is_no_report(
        self, make_client: MakeClient, headers: Dict[str, str]
    ) -> None:
        with pytest.raises(NormapiError):
            make_client(Network(report(headers))).validate_report("<a/>")


def test_validate_passes_the_pdf_check(make_client: MakeClient) -> None:
    network = Network(json_response(result({})))

    make_client(network).validate(PDF, pdf="check")

    assert network.urls == ["https://api.normapi.de/v1/validate?pdf=check"]


EXPLANATION = {
    "meaning": "m",
    "cause": "c",
    "fix": "f",
    "url": "https://normapi.com/de/fehler#BR-CO-16",
}


def result(changed: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "acceptable": False,
        "wellFormed": True,
        "schemaValid": True,
        "schematronValid": False,
        "businessRulesEvaluated": True,
        "rulesetVersion": "v2026-08-31",
        "scenario": "EN16931 (CII)",
        "findings": [
            {
                "code": "BR-CO-16",
                "severity": "ERROR",
                "text": "t",
                "origin": "SCHEMATRON",
                "location": None,
                "line": None,
                "column": None,
                "test": None,
                "explanation": EXPLANATION,
                **changed,
            }
        ],
    }


class TestThePlainWordsOnAFinding:
    def read(self, make_client: MakeClient, changed: Dict[str, Any]) -> Any:
        network = Network(json_response(result(changed)))
        return make_client(network).validate("<a/>")["findings"][0]

    def test_carries_what_is_wrong_what_is_right_and_the_invoices_own_figures(
        self, make_client: MakeClient
    ) -> None:
        words = {
            **EXPLANATION,
            "problem": "Der Zahlbetrag passt nicht zu den übrigen Summen der Rechnung.",
            "correction": "Der Zahlbetrag ist der Gesamtbetrag mit Umsatzsteuer.",
        }
        here = "In dieser Rechnung steht 999,99 EUR, rechnerisch sind es 336,90 EUR."

        finding = self.read(make_client, {"explanation": words, "inThisInvoice": here})

        assert finding["explanation"] == words
        assert finding["inThisInvoice"] == here

    def test_leaves_them_out_where_none_are_sent_and_drops_one_that_is_not_text(
        self, make_client: MakeClient
    ) -> None:
        older = self.read(make_client, {})
        odd = self.read(
            make_client, {"explanation": {**EXPLANATION, "problem": 7}, "inThisInvoice": None}
        )

        for finding in (older, odd):
            assert finding["explanation"] == EXPLANATION
            assert "inThisInvoice" not in finding
