"""Generation's query, against the built package. Ported from generation.test.mjs."""

from __future__ import annotations

import httpx

import normapi

from .conftest import BUSINESS_INVOICE as INVOICE
from .conftest import MakeClient, Network, document_response


class TestGenerateInvoice:
    def test_asks_for_nothing_it_was_not_given(self, make_client: MakeClient) -> None:
        network = Network(document_response("<Invoice/>"))

        make_client(network).generate_invoice(INVOICE)

        assert network.urls[0] == "https://api.normapi.de/v1/invoices"
        assert network.first.method == "POST"
        assert network.first.headers["Content-Type"] == "application/json"

    def test_sends_the_syntax_and_the_profile(self, make_client: MakeClient) -> None:
        network = Network(document_response(headers={"X-Normapi-Scenario": "EN16931 (CII)"}))

        result = make_client(network).generate_invoice(INVOICE, syntax="cii", profile="en16931")

        assert network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=cii&profile=en16931"
        assert result["scenario"] == "EN16931 (CII)"
        assert result["ignoredFields"] == []

    def test_lists_the_fields_the_service_ignored(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(
                headers={"X-Normapi-Ignored-Fields": "lines[0].articleNumber, customerNumber"}
            )
        )

        result = make_client(network).generate_invoice(INVOICE)

        assert result["ignoredFields"] == ["lines[0].articleNumber", "customerNumber"]

    def test_keeps_the_plus_n_more_the_service_appends_as_it_came(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response(headers={"X-Normapi-Ignored-Fields": "a, b, +18 more"}))

        assert make_client(network).generate_invoice(INVOICE)["ignoredFields"] == [
            "a",
            "b",
            "+18 more",
        ]

    def test_returns_the_document_and_the_provenance_headers(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(
                "<Invoice>über</Invoice>",
                headers={
                    "Content-Type": "application/xml",
                    "X-Normapi-Ruleset": "v2026-01-31",
                    "X-Normapi-Scenario": "EN16931 XRechnung (UBL Invoice)",
                },
            )
        )

        result = make_client(network).generate_invoice(INVOICE)

        assert result == {
            "xml": "<Invoice>über</Invoice>",
            "rulesetVersion": "v2026-01-31",
            "scenario": "EN16931 XRechnung (UBL Invoice)",
            "ignoredFields": [],
            "customer": None,
            "customerQuota": None,
            "nextRelease": None,
        }

    def test_reads_the_document_as_utf_8_whatever_the_content_type_says(
        self, make_client: MakeClient
    ) -> None:
        body = "﻿<Invoice>ü</Invoice>".encode()
        network = Network(document_response(body, headers={"Content-Type": "text/plain"}))

        assert make_client(network).generate_invoice(INVOICE)["xml"] == "<Invoice>ü</Invoice>"

    def test_sends_the_invoice_as_compact_json_with_its_characters_as_they_are(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response())

        make_client(network).generate_invoice(
            {**INVOICE, "note": "Grüße"},
            pdf_language="de",
        )

        assert network.first.content.startswith(b'{"invoiceNumber":"SM-2026-047",')
        assert "Grüße".encode() in network.first.content


class TestGenerateInvoicePdf:
    def test_stays_xrechnung_without_a_profile(self, make_client: MakeClient) -> None:
        network = Network(document_response(b"%PDF"))

        make_client(network).generate_invoice_pdf(INVOICE)

        assert network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=zugferd"

    def test_makes_an_en16931_hybrid_on_request(self) -> None:
        network = Network(document_response(b"%PDF"))

        result = normapi.generate_invoice_pdf(
            INVOICE, profile="en16931", http_client=httpx.Client(transport=network.transport)
        )

        assert (
            network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=en16931"
        )
        assert result["pdf"] == b"%PDF"

    def test_returns_bytes_that_are_not_text(self, make_client: MakeClient) -> None:
        pdf = b"%PDF-1.7\n\xff\xfe\x00binary\x80"
        network = Network(document_response(pdf))

        result = make_client(network).generate_invoice_pdf(INVOICE)

        assert result["pdf"] == pdf
        assert isinstance(result["pdf"], bytes)

    class TestTheLetterhead:
        def test_sends_nothing_about_it_without_the_option(self, make_client: MakeClient) -> None:
            network = Network(document_response(b"%PDF"))

            make_client(network).generate_invoice_pdf(INVOICE)

            assert network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=zugferd"

        def test_sends_letterhead_none_as_a_query_parameter(self, make_client: MakeClient) -> None:
            network = Network(document_response(b"%PDF"))

            make_client(network).generate_invoice_pdf(INVOICE, letterhead="none")

            assert network.urls[0] == (
                "https://api.normapi.de/v1/invoices?syntax=zugferd&letterhead=none"
            )

        def test_sends_letterhead_auto_when_it_is_asked_for_by_name(self) -> None:
            network = Network(document_response(b"%PDF"))

            normapi.generate_invoice_pdf(
                INVOICE, letterhead="auto", http_client=httpx.Client(transport=network.transport)
            )

            assert network.urls[0] == (
                "https://api.normapi.de/v1/invoices?syntax=zugferd&letterhead=auto"
            )

        def test_keeps_the_profile_and_the_letterhead_apart(self, make_client: MakeClient) -> None:
            network = Network(document_response(b"%PDF"))

            make_client(network).generate_invoice_pdf(INVOICE, profile="en16931", letterhead="none")

            assert network.urls[0] == (
                "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=en16931&letterhead=none"
            )

        def test_names_the_letterhead_the_pdf_is_printed_on(self, make_client: MakeClient) -> None:
            network = Network(
                document_response(
                    b"%PDF", headers={"X-Normapi-Letterhead": "lh_9f2c4e1a7b3d45f6a8c0e2b4d6f81357"}
                )
            )

            result = make_client(network).generate_invoice_pdf(INVOICE)

            assert result["letterhead"] == "lh_9f2c4e1a7b3d45f6a8c0e2b4d6f81357"
            assert result["letterheadSkipped"] is None

        def test_says_why_the_letterhead_was_left_out(self, make_client: MakeClient) -> None:
            network = Network(
                document_response(
                    b"%PDF",
                    headers={
                        "X-Normapi-Letterhead": "none",
                        "X-Normapi-Letterhead-Skipped": "seller-mismatch",
                    },
                )
            )

            result = make_client(network).generate_invoice_pdf(INVOICE)

            assert result["letterhead"] is None
            assert result["letterheadSkipped"] == "seller-mismatch"

        def test_passes_a_reason_it_does_not_know_as_it_came(self, make_client: MakeClient) -> None:
            network = Network(
                document_response(
                    b"%PDF",
                    headers={
                        "X-Normapi-Letterhead": "none",
                        "X-Normapi-Letterhead-Skipped": "a-reason-from-a-later-release",
                    },
                )
            )

            result = make_client(network).generate_invoice_pdf(INVOICE)

            assert result["letterheadSkipped"] == "a-reason-from-a-later-release"

        def test_has_neither_without_the_headers(self, make_client: MakeClient) -> None:
            network = Network(document_response(b"%PDF"))

            result = make_client(network).generate_invoice_pdf(INVOICE)

            assert result["letterhead"] is None
            assert result["letterheadSkipped"] is None

    def test_returns_the_provenance_headers(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(
                b"%PDF",
                headers={
                    "X-Normapi-Ruleset": "v2026-01-31",
                    "X-Normapi-Scenario": "EN16931 XRechnung (CII)",
                    "X-Normapi-Ignored-Fields": "pdfLanguage",
                },
            )
        )

        result = make_client(network).generate_invoice_pdf(INVOICE)

        assert result["rulesetVersion"] == "v2026-01-31"
        assert result["scenario"] == "EN16931 XRechnung (CII)"
        assert result["ignoredFields"] == ["pdfLanguage"]
