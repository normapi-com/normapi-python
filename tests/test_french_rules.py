"""The French rules on the request side (``rules="france"``) and the three fields
a result adds for them. Ported from french-rules.test.mjs.
"""

from __future__ import annotations

from typing import Any, Dict

import httpx
import pytest

import normapi
from normapi import NormapiError

from .conftest import MakeClient, Network, json_response


def result(**extra: Any) -> Dict[str, Any]:
    return {
        "acceptable": True,
        "wellFormed": True,
        "schemaValid": True,
        "schematronValid": True,
        "businessRulesEvaluated": True,
        "rulesetVersion": "v2026-08-31",
        "scenario": "EN16931 (CII)",
        "findings": [],
        **extra,
    }


class TestTheRulesOption:
    def test_sends_rules_france_for_rules_france(self, make_client: MakeClient) -> None:
        network = Network(json_response(result(rules="france")))

        make_client(network).validate("<Invoice/>", rules="france")

        assert network.urls[0] == "https://api.normapi.de/v1/validate?rules=france"
        assert network.first.method == "POST"

    def test_passes_rules_through_the_one_shot_validate(self) -> None:
        network = Network(json_response(result(rules="france")))

        normapi.validate(
            "<Invoice/>", rules="france", http_client=httpx.Client(transport=network.transport)
        )

        assert network.urls[0] == "https://api.normapi.de/v1/validate?rules=france"

    def test_sends_no_query_when_no_rules_are_asked_for(self, make_client: MakeClient) -> None:
        network = Network(json_response(result()))

        make_client(network).validate("<Invoice/>")

        assert network.urls[0] == "https://api.normapi.de/v1/validate"

    def test_throws_the_services_refusal_of_rules_it_does_not_know(
        self, make_client: MakeClient
    ) -> None:
        network = Network(
            json_response(
                {
                    "type": "about:blank",
                    "title": "Bad Request",
                    "status": 400,
                    "detail": "Unknown rules 'spain'. Allowed: france.",
                },
                400,
            )
        )

        # The option is typed "france" only; the service is what refuses another word.
        with pytest.raises(NormapiError) as caught:
            make_client(network).validate("<Invoice/>", rules="spain")  # type: ignore[arg-type]

        assert network.urls[0] == "https://api.normapi.de/v1/validate?rules=spain"
        assert caught.value.status == 400
        assert "Allowed: france" in caught.value.detail


class TestTheFieldsOfAResultUnderTheFrenchRules:
    NOT_CHECKED = [
        "siren-status",
        "ppf-directory",
        "invoice-number-uniqueness",
        "rules-outside-schematron",
    ]

    def test_reads_rules_and_not_checked_of_a_result_the_french_rules_judged(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result(rules="france", notChecked=self.NOT_CHECKED)))

        parsed = make_client(network).validate("<Invoice/>", rules="france")

        assert parsed["rules"] == "france"
        assert parsed["notChecked"] == self.NOT_CHECKED
        assert "suggestedRules" not in parsed

    def test_reads_suggested_rules_of_a_german_result(self, make_client: MakeClient) -> None:
        network = Network(json_response(result(suggestedRules="france")))

        parsed = make_client(network).validate("<Invoice/>")

        assert parsed["suggestedRules"] == "france"
        assert "rules" not in parsed
        assert "notChecked" not in parsed

    def test_passes_on_a_rule_set_it_does_not_know_in_rules_and_in_suggested_rules(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result(rules="austria", suggestedRules="austria")))

        parsed = make_client(network).validate("<Invoice/>")

        assert parsed["rules"] == "austria"
        assert parsed["suggestedRules"] == "austria"

    def test_leaves_all_three_off_a_result_that_does_not_send_them(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(result()))

        parsed = make_client(network).validate("<Invoice/>")

        assert "rules" not in parsed
        assert "suggestedRules" not in parsed
        assert "notChecked" not in parsed

    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param({"rules": True}, id="rules that are not text"),
            pytest.param({"rules": None}, id="rules that are null"),
            pytest.param({"rules": ""}, id="rules that are empty"),
            pytest.param({"suggestedRules": 1}, id="suggestedRules that are not text"),
            pytest.param({"suggestedRules": None}, id="suggestedRules that are null"),
            pytest.param({"suggestedRules": ""}, id="suggestedRules that are empty"),
            pytest.param({"notChecked": "siren-status"}, id="notChecked that is not a list"),
            pytest.param(
                {"notChecked": ["siren-status", 7]}, id="notChecked holding more than text"
            ),
        ],
    )
    def test_refuses_a_result_with(self, make_client: MakeClient, extra: Dict[str, Any]) -> None:
        network = Network(json_response(result(**extra)))

        with pytest.raises(NormapiError, match="unexpected response shape"):
            make_client(network).validate("<Invoice/>")
