"""Explanations on findings, and the fields of a refused generation. Ported from
the TypeScript client's explanations.test.mjs; each test runs against the sync
and the async client.
"""

from __future__ import annotations

from typing import Any, Dict, List, cast

import httpx
import pytest

import normapi
from normapi import InvoiceNotPermittedError, NormapiError

from .conftest import MakeClient, Network, json_response

EXPLANATION = {
    "meaning": "Der Zahlbetrag (BT-115) muss rechnerisch aufgehen.",
    "cause": "Gleitkomma-Arithmetik im Quellsystem.",
    "fix": "Rechnen Sie Beträge durchgängig mit Dezimalarithmetik.",
    "url": "https://normapi.de/fehler/br-co-16",
}

FINDING: Dict[str, Any] = {
    "code": "BR-CO-16",
    "severity": "ERROR",
    "text": "[BR-CO-16]-Amount due for payment (BT-115) = ...",
    "origin": "SCHEMATRON",
    "location": "/Q{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice[1]",
    "line": None,
    "column": None,
    "test": None,
    "explanation": EXPLANATION,
}


def result(findings: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "acceptable": False,
        "wellFormed": True,
        "schemaValid": True,
        "schematronValid": False,
        "businessRulesEvaluated": True,
        "rulesetVersion": "v2026-08-31",
        "scenario": "EN16931 XRechnung (UBL Invoice)",
        "findings": findings,
    }


def refusal(findings: List[Any]) -> Dict[str, Any]:
    return {
        "type": "https://normapi.de/problems/invoice-not-permitted",
        "title": "Invoice not permitted by the rule set",
        "status": 422,
        "detail": (
            "The data describes an invoice the rule set does not permit. Each finding names the "
            "violated rule and the request fields it concerns. Fields to correct: buyer.vatId "
            "(BR-CO-09)."
        ),
        "rulesetVersion": "v2026-08-31",
        "findings": findings,
    }


def refused(make_client: MakeClient, body: Dict[str, Any]) -> InvoiceNotPermittedError:
    network = Network(json_response(body, 422))
    with pytest.raises(InvoiceNotPermittedError) as caught:
        make_client(network).generate_invoice(cast(Any, {}))
    return caught.value


class TestExplanations:
    def test_asks_for_the_configured_language(self, make_client: MakeClient) -> None:
        network = Network(json_response(result([FINDING])))

        make_client(network, language="de").validate("<Invoice/>")

        assert network.first.headers["Accept-Language"] == "de"

    def test_passes_the_language_through_the_one_shot_validate(self) -> None:
        network = Network(json_response(result([FINDING])))

        normapi.validate(
            "<Invoice/>", language="en", http_client=httpx.Client(transport=network.transport)
        )

        assert network.first.headers["Accept-Language"] == "en"

    def test_sends_no_language_header_when_none_is_configured(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result([FINDING])))

        make_client(network).validate("<Invoice/>")

        assert "Accept-Language" not in network.first.headers

    def test_returns_the_explanation_a_finding_carries(self, make_client: MakeClient) -> None:
        network = Network(json_response(result([FINDING])))

        parsed = make_client(network).validate("<Invoice/>")

        assert parsed["findings"][0]["explanation"] == EXPLANATION

    def test_reads_a_finding_from_a_deployment_without_explanations_as_unexplained(
        self, make_client: MakeClient
    ) -> None:
        older = {key: value for key, value in FINDING.items() if key != "explanation"}
        network = Network(json_response(result([older])))

        parsed = make_client(network).validate("<Invoice/>")

        assert parsed["findings"][0]["explanation"] is None

    def test_refuses_an_explanation_whose_link_is_not_an_https_page(
        self, make_client: MakeClient
    ) -> None:
        for url in ("javascript:alert(1)", "http://normapi.de/fehler/br-co-16", "https://", ""):
            hostile = {**FINDING, "explanation": {**EXPLANATION, "url": url}}
            network = Network(json_response(result([hostile])))

            with pytest.raises(NormapiError, match="unexpected response shape"):
                make_client(network).validate("<Invoice/>")

    def test_refuses_an_explanation_that_is_incomplete_or_no_record(
        self, make_client: MakeClient
    ) -> None:
        broken_ones: List[Any] = [
            {"meaning": "m", "cause": "c", "url": EXPLANATION["url"]},
            "text",
            7,
            [],
        ]
        for broken in broken_ones:
            network = Network(json_response(result([{**FINDING, "explanation": broken}])))

            with pytest.raises(NormapiError, match="unexpected response shape"):
                make_client(network).validate("<Invoice/>")

    def test_explains_the_findings_of_a_refused_generation(self, make_client: MakeClient) -> None:
        network = Network(json_response(refusal([FINDING]), 422))

        with pytest.raises(InvoiceNotPermittedError) as caught:
            make_client(network, language="de").generate_invoice(cast(Any, {}))

        assert caught.value.findings[0]["explanation"] == EXPLANATION
        assert network.first.headers["Accept-Language"] == "de"


class TestTheFieldsOfARefusedGeneration:
    def test_names_the_request_fields_each_finding_concerns(self, make_client: MakeClient) -> None:
        error = refused(
            make_client,
            refusal(
                [
                    {**FINDING, "code": "BR-CO-09", "fields": ["buyer.vatId"]},
                    {
                        **FINDING,
                        "code": "BR-CL-23",
                        "severity": "WARNING",
                        "fields": ["lines[1].unit"],
                    },
                ]
            ),
        )

        assert error.findings[0]["fields"] == ["buyer.vatId"]
        assert error.findings[1]["fields"] == ["lines[1].unit"]

    def test_collects_the_fields_of_the_errors_each_once_without_the_warnings(
        self, make_client: MakeClient
    ) -> None:
        error = refused(
            make_client,
            refusal(
                [
                    {**FINDING, "code": "BR-DE-16", "fields": ["seller.vatId", "seller.taxNumber"]},
                    {
                        **FINDING,
                        "code": "BR-CO-26",
                        "fields": ["seller.identifier", "seller.vatId"],
                    },
                    {
                        **FINDING,
                        "code": "BR-CL-23",
                        "severity": "WARNING",
                        "fields": ["lines[1].unit"],
                    },
                ]
            ),
        )

        assert error.fields == ["seller.vatId", "seller.taxNumber", "seller.identifier"]

    def test_reads_a_refusal_from_a_deployment_without_fields_as_naming_none(
        self, make_client: MakeClient
    ) -> None:
        error = refused(make_client, refusal([FINDING]))

        assert error.findings[0]["fields"] == []
        assert error.fields == []

    def test_keeps_a_finding_whose_fields_are_not_a_list_of_names_and_its_names_only(
        self, make_client: MakeClient
    ) -> None:
        error = refused(
            make_client,
            refusal(
                [
                    {**FINDING, "fields": "buyer.vatId"},
                    {**FINDING, "fields": ["buyer.vatId", 7, None]},
                ]
            ),
        )

        assert len(error.findings) == 2
        assert error.findings[0]["fields"] == []
        assert error.findings[1]["fields"] == ["buyer.vatId"]

    def test_leaves_out_a_finding_it_cannot_read_and_keeps_the_rest(
        self, make_client: MakeClient
    ) -> None:
        error = refused(
            make_client,
            refusal(
                [{**FINDING, "origin": "PEPPOL"}, "not a finding", {**FINDING, "fields": ["a"]}]
            ),
        )

        assert [finding["fields"] for finding in error.findings] == [["a"]]

    def test_carries_the_ruleset_version_and_the_detail(self, make_client: MakeClient) -> None:
        error = refused(make_client, refusal([FINDING]))

        assert error.ruleset_version == "v2026-08-31"
        assert error.status == 422
        assert "Fields to correct: buyer.vatId (BR-CO-09)." in error.detail
        assert str(error) == "invoice not permitted by the rule set"

    def test_has_an_empty_ruleset_version_when_the_problem_names_none(
        self, make_client: MakeClient
    ) -> None:
        body = refusal([FINDING])
        del body["rulesetVersion"]

        assert refused(make_client, body).ruleset_version == ""

    def test_a_422_without_findings_is_a_plain_error(self, make_client: MakeClient) -> None:
        network = Network(
            json_response(
                {
                    "type": "https://normapi.de/problems/pdf-not-pdfa",
                    "title": "Your PDF cannot become a PDF/A-3",
                    "status": 422,
                    "detail": "The PDF cannot be converted.",
                },
                422,
            )
        )

        with pytest.raises(NormapiError) as caught:
            make_client(network, api_key="nk").generate_invoice(cast(Any, {}))

        assert not isinstance(caught.value, InvoiceNotPermittedError)
        assert caught.value.status == 422
        assert caught.value.detail == "The PDF cannot be converted."


class TestFrenchAndTheOriginsOfTheFrenchRules:
    EXPLANATION_FR = {
        "meaning": "Toute facture doit porter trois notes.",
        "cause": "Les mentions obligatoires manquent dans le système source.",
        "fix": "Ajoutez les notes PMT, PMD et AAB.",
        "url": "https://normapi.com/en/errors#BR-FR-05",
    }

    # What ?rules=france answers: the PDF/A findings and NormAPI's own notes carry
    # no explanation and no position, and every finding names its rule.
    PDFA = {
        "code": "PDFA-6.2.11.4.1-2",
        "severity": "ERROR",
        "text": "The font program is not embedded (3×)",
        "origin": "PDFA",
        "location": None,
        "line": None,
        "column": None,
        "test": None,
        "explanation": None,
        "rule": "PDFA-6.2.11.4.1-2",
    }
    NOTE = {
        "code": "NORMAPI-FX-XMP-MISSING",
        "severity": "ERROR",
        "text": "The PDF carries no Factur-X XMP metadata.",
        "origin": "NORMAPI",
        "location": None,
        "line": None,
        "column": None,
        "test": None,
        "explanation": None,
        "rule": "NORMAPI-FX-XMP-MISSING",
    }

    @property
    def french(self) -> Dict[str, Any]:
        return {
            **FINDING,
            "code": "BR-FR-05_BT-22-1",
            "rule": "BR-FR-05",
            "explanation": self.EXPLANATION_FR,
        }

    def test_sends_accept_language_fr_for_language_fr(self, make_client: MakeClient) -> None:
        network = Network(json_response(result([self.french])))

        make_client(network, language="fr").validate("<Invoice/>")

        assert network.first.headers["Accept-Language"] == "fr"

    def test_passes_fr_through_the_one_shot_validate_and_explain_rule(self) -> None:
        validating = Network(json_response(result([self.french])))
        normapi.validate(
            "<Invoice/>", language="fr", http_client=httpx.Client(transport=validating.transport)
        )
        assert validating.first.headers["Accept-Language"] == "fr"

        explaining = Network(
            json_response(
                {"code": "BR-FR-05", "language": "fr", "explanation": self.EXPLANATION_FR}
            )
        )
        normapi.explain_rule(
            "BR-FR-05", language="fr", http_client=httpx.Client(transport=explaining.transport)
        )
        assert explaining.first.headers["Accept-Language"] == "fr"

    def test_reads_a_rule_explained_in_french(self, make_client: MakeClient) -> None:
        network = Network(
            json_response(
                {"code": "BR-FR-05", "language": "fr", "explanation": self.EXPLANATION_FR}
            )
        )

        info = make_client(network, language="fr").explain_rule("BR-FR-05_BT-21")

        assert info == {"code": "BR-FR-05", "language": "fr", "explanation": self.EXPLANATION_FR}

    def test_reads_a_french_explanation_on_a_finding_with_the_rule_it_belongs_to(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result([self.french])))

        parsed = make_client(network, language="fr").validate("<Invoice/>")

        assert parsed["findings"][0]["code"] == "BR-FR-05_BT-22-1"
        assert parsed["findings"][0]["rule"] == "BR-FR-05"
        assert parsed["findings"][0]["explanation"] == self.EXPLANATION_FR

    def test_keeps_a_result_whole_when_it_holds_pdfa_and_normapi_findings(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result([FINDING, self.PDFA, self.NOTE, self.french])))

        parsed = make_client(network).validate("<Invoice/>")

        assert [finding["origin"] for finding in parsed["findings"]] == [
            "SCHEMATRON",
            "PDFA",
            "NORMAPI",
            "SCHEMATRON",
        ]
        assert parsed["findings"][1]["rule"] == "PDFA-6.2.11.4.1-2"
        assert parsed["findings"][2]["rule"] == "NORMAPI-FX-XMP-MISSING"
        assert parsed["findings"][1]["explanation"] is None

    def test_leaves_rule_off_a_finding_of_a_german_result_which_does_not_send_it(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result([FINDING])))

        parsed = make_client(network).validate("<Invoice/>")

        assert "rule" not in parsed["findings"][0]

    def test_a_null_rule_is_left_off_too(self, make_client: MakeClient) -> None:
        network = Network(json_response(result([{**FINDING, "rule": None}])))

        assert "rule" not in make_client(network).validate("<Invoice/>")["findings"][0]

    def test_still_refuses_an_origin_it_does_not_know_and_a_rule_that_is_not_text(
        self, make_client: MakeClient
    ) -> None:
        unknown = Network(json_response(result([{**FINDING, "origin": "PEPPOL"}])))
        with pytest.raises(NormapiError):
            make_client(unknown).validate("<Invoice/>")

        odd = Network(json_response(result([{**FINDING, "rule": 7}])))
        with pytest.raises(NormapiError):
            make_client(odd).validate("<Invoice/>")

    def test_refuses_a_finding_that_lacks_a_field_the_service_always_sends(
        self, make_client: MakeClient
    ) -> None:
        for key in ("location", "line", "column", "test", "code", "text", "severity"):
            broken = {name: value for name, value in FINDING.items() if name != key}
            network = Network(json_response(result([broken])))

            with pytest.raises(NormapiError, match="unexpected response shape"):
                make_client(network).validate("<Invoice/>")

    def test_reads_a_line_and_column_written_as_whole_numbers(
        self, make_client: MakeClient
    ) -> None:
        schema = {**FINDING, "origin": "SCHEMA", "line": 12, "column": 7, "explanation": None}
        network = Network(json_response(result([schema])))

        finding = make_client(network).validate("<Invoice/>")["findings"][0]

        assert (finding["line"], finding["column"]) == (12, 7)

    def test_refuses_a_line_that_is_no_whole_number(self, make_client: MakeClient) -> None:
        for line in (1.5, "12", True):
            network = Network(json_response(result([{**FINDING, "line": line}])))

            with pytest.raises(NormapiError):
                make_client(network).validate("<Invoice/>")
