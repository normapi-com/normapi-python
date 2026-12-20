"""Peppol BIS Billing 3.0 on the client's side. Ported from peppol.test.mjs.

A Peppol finding carries no test (``"test": None``): OpenPeppol's rule files run
on NormAPI's server only, and a result shows their messages but never their
assertions. The unknown rule set is pinned in ``test_french_rules.py``
(``austria``), so it has no twin here.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

import httpx
import pytest

import normapi
from normapi import InvoiceInput

from .conftest import MakeClient, Network, document_response, json_response, load_parse_responses

NEXT = "Peppol BIS Billing 3.1.0 (OpenPeppol, CEN 1.3.17)"

R010: Dict[str, Any] = {
    "code": "PEPPOL-EN16931-R010",
    "severity": "ERROR",
    "text": "Buyer electronic address MUST be provided",
    "origin": "SCHEMATRON",
    "location": "/*:Invoice[1]",
    "line": None,
    "column": None,
    "test": None,
    "explanation": {
        "meaning": "The buyer needs an electronic address (BT-49).",
        "cause": "The invoice names no address the buyer receives Peppol invoices at.",
        "fix": "Add the buyer’s Peppol participant id with its scheme.",
        "url": "https://normapi.com/en/rules/peppol-en16931-r010",
    },
}


def result(**extra: Any) -> Dict[str, Any]:
    return {
        "acceptable": True,
        "wellFormed": True,
        "schemaValid": True,
        "schematronValid": True,
        "businessRulesEvaluated": True,
        "rulesetVersion": "Peppol BIS Billing 3.0.22 (OpenPeppol, CEN 1.3.16)",
        "scenario": "Peppol BIS Billing 3.0 (UBL Invoice)",
        "findings": [],
        "rules": "peppol",
        **extra,
    }


# A Peppol BIS invoice: both electronic addresses carry a scheme from Peppol's list.
INVOICE: InvoiceInput = {
    "invoiceNumber": "P-2026-001",
    "issueDate": "2026-12-18",
    "currency": "EUR",
    "buyerReference": "PO-4711",
    "seller": {
        "name": "Studio Muster Grafikdesign",
        "vatId": "DE312456789",
        "electronicAddress": "4000001000005",
        "electronicAddressScheme": "0088",
        "address": {"city": "Freiburg im Breisgau", "postcode": "79098", "country": "DE"},
    },
    "buyer": {
        "name": "Beispiel Handel GmbH",
        "electronicAddress": "ATU12345678",
        "electronicAddressScheme": "9914",
        "address": {"city": "Wien", "postcode": "1010", "country": "AT"},
    },
    "payment": {"meansCode": "58", "iban": "DE31680501012345678901"},
    "lines": [
        {
            "name": "Logo",
            "quantity": 1,
            "unit": "C62",
            "unitPrice": "1200.00",
            "vatCategory": "AE",
            "vatRate": 0,
        }
    ],
}

HEADERS = {
    "X-Normapi-Next-Ruleset": NEXT,
    "X-Normapi-Next-Ruleset-From": "2027-02-22",
    "X-Normapi-Next-Ruleset-Acceptable": "true",
}


class TestValidateUnderThePeppolRules:
    def test_sends_rules_peppol(self, make_client: MakeClient) -> None:
        network = Network(json_response(result()))

        make_client(network).validate("<Invoice/>", rules="peppol")

        assert network.urls[0] == "https://api.normapi.de/v1/validate?rules=peppol"

    def test_reads_next_release_of_a_peppol_result(self, make_client: MakeClient) -> None:
        next_release = {
            "rulesetVersion": NEXT,
            "mandatoryFrom": "2027-02-22",
            "acceptable": False,
            "findings": [R010],
        }
        network = Network(json_response(result(nextRelease=next_release)))

        parsed = make_client(network).validate("<Invoice/>")

        assert parsed["rules"] == "peppol"
        assert parsed["nextRelease"] == next_release

    def test_leaves_next_release_out_when_the_service_sends_none(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result()))

        parsed = make_client(network).validate("<Invoice/>")

        assert "nextRelease" not in parsed

    @pytest.mark.parametrize(
        "next_release",
        [
            pytest.param({"rulesetVersion": 3}, id="not one"),
            pytest.param(None, id="null"),
            pytest.param(
                {
                    "rulesetVersion": NEXT,
                    "mandatoryFrom": "2027-02-22",
                    "acceptable": False,
                    "findings": [{**R010, "origin": "PEPPOL-NETWORK"}],
                },
                id="a finding of an origin the client does not know",
            ),
        ],
    )
    def test_drops_a_next_release_that_is_not_one_keeping_the_verdict(
        self, make_client: MakeClient, next_release: Optional[Dict[str, Any]]
    ) -> None:
        network = Network(
            json_response(result(acceptable=False, findings=[R010], nextRelease=next_release))
        )

        parsed = make_client(network).validate("<Invoice/>")

        assert parsed["acceptable"] is False
        assert parsed["findings"] == [R010]
        assert "nextRelease" not in parsed


class TestGenerateInvoiceWithProfilePeppol:
    def test_sends_profile_peppol(self, make_client: MakeClient) -> None:
        network = Network(document_response())

        make_client(network).generate_invoice(INVOICE, profile="peppol")

        assert network.urls[0] == "https://api.normapi.de/v1/invoices?profile=peppol"

    def test_reads_the_next_release_headers(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(
                headers={**HEADERS, "X-Normapi-Next-Ruleset-Findings": "PEPPOL-EN16931-R062"}
            )
        )

        generated = make_client(network).generate_invoice(INVOICE, profile="peppol")

        assert generated["nextRelease"] == {
            "rulesetVersion": NEXT,
            "mandatoryFrom": "2027-02-22",
            "acceptable": True,
            "findingCodes": ["PEPPOL-EN16931-R062"],
        }

    def test_splits_the_findings_header_on_commas(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(
                headers={
                    **HEADERS,
                    "X-Normapi-Next-Ruleset-Acceptable": "false",
                    "X-Normapi-Next-Ruleset-Findings": "PEPPOL-EN16931-R010, PEPPOL-EN16931-R020",
                }
            )
        )

        generated = make_client(network).generate_invoice(INVOICE, profile="peppol")

        next_release = generated["nextRelease"]
        assert next_release is not None
        assert next_release["acceptable"] is False
        assert next_release["findingCodes"] == ["PEPPOL-EN16931-R010", "PEPPOL-EN16931-R020"]

    def test_has_no_finding_codes_without_the_findings_header(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response(headers=HEADERS))

        generated = make_client(network).generate_invoice(INVOICE, profile="peppol")

        next_release = generated["nextRelease"]
        assert next_release is not None
        assert next_release["findingCodes"] == []

    def test_next_release_is_none_without_the_headers(self, make_client: MakeClient) -> None:
        network = Network(document_response())

        generated = make_client(network).generate_invoice(INVOICE, profile="peppol")

        assert generated["nextRelease"] is None

    @pytest.mark.parametrize(
        "headers",
        [
            pytest.param({"X-Normapi-Next-Ruleset": NEXT}, id="the ruleset alone"),
            pytest.param(
                {"X-Normapi-Next-Ruleset": NEXT, "X-Normapi-Next-Ruleset-From": "2027-02-22"},
                id="the ruleset and its date without the verdict",
            ),
            pytest.param(
                {**HEADERS, "X-Normapi-Next-Ruleset-Acceptable": "yes"},
                id="a verdict that is neither true nor false",
            ),
        ],
    )
    def test_next_release_is_none_when_the_headers_are_incomplete(
        self, make_client: MakeClient, headers: Dict[str, str]
    ) -> None:
        network = Network(document_response("<Invoice>kept</Invoice>", headers=headers))

        generated = make_client(network).generate_invoice(INVOICE, profile="peppol")

        assert generated["nextRelease"] is None
        assert generated["xml"] == "<Invoice>kept</Invoice>"


def test_reads_profile_peppol(make_client: MakeClient) -> None:
    body = {**copy.deepcopy(load_parse_responses()["kosit-ubl-validate"]), "profile": "peppol"}
    network = Network(json_response(body))

    parsed = make_client(network).parse("<Invoice/>")

    assert parsed["profile"] == "peppol"


class TestExplainRuleWithThePeppolTexts:
    RULE: Dict[str, Any] = {
        "code": "PEPPOL-EN16931-R010",
        "language": "en",
        "explanation": R010["explanation"],
    }

    def test_explain_rule_sends_rules_peppol(self, make_client: MakeClient) -> None:
        network = Network(json_response({**self.RULE, "rules": "peppol"}))

        make_client(network).explain_rule("PEPPOL-EN16931-R010", rules="peppol")

        assert network.urls[0] == "https://api.normapi.de/v1/rules/PEPPOL-EN16931-R010?rules=peppol"

    def test_explain_rule_passes_rules_through_the_one_shot_function(self) -> None:
        network = Network(json_response({**self.RULE, "rules": "peppol"}))

        normapi.explain_rule(
            "PEPPOL-EN16931-R010",
            rules="peppol",
            http_client=httpx.Client(transport=network.transport),
        )

        assert network.urls[0] == "https://api.normapi.de/v1/rules/PEPPOL-EN16931-R010?rules=peppol"

    def test_explain_rule_reads_which_texts_answered(self, make_client: MakeClient) -> None:
        peppol = Network(json_response({**self.RULE, "rules": "peppol"}))
        shared = Network(json_response(self.RULE))

        from_peppol = make_client(peppol).explain_rule("PEPPOL-EN16931-R010", rules="peppol")
        from_shared = make_client(shared).explain_rule("PEPPOL-EN16931-R010")

        assert from_peppol is not None
        assert from_peppol.get("rules") == "peppol"
        assert shared.urls[0] == "https://api.normapi.de/v1/rules/PEPPOL-EN16931-R010"
        assert from_shared is not None
        assert "rules" not in from_shared

    @pytest.mark.parametrize("rules", [7, None, ""])
    def test_explain_rule_keeps_the_explanation_and_leaves_rules_out_when_rules_is_no_name(
        self, make_client: MakeClient, rules: object
    ) -> None:
        network = Network(json_response({**self.RULE, "rules": rules}))

        info = make_client(network).explain_rule("PEPPOL-EN16931-R010", rules="peppol")

        assert info == self.RULE
