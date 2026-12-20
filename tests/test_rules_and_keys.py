"""Rule lookups and the API key. Ported from rules-and-keys.test.mjs."""

from __future__ import annotations

import httpx
import pytest

import normapi
from normapi import NormapiError, RateLimitError

from .conftest import MakeClient, Network, empty_response, json_response

EXPLANATION = {
    "meaning": "Every XRechnung needs a buyer reference in BT-10.",
    "cause": "It is usually missing because the buyer never sent one.",
    "fix": "Enter the Leitweg-ID or the reference the buyer gave you.",
    "url": "https://normapi.com/en/errors/br-de-15",
}
RULE = {"code": "BR-DE-15", "language": "en", "explanation": EXPLANATION}


class TestExplainRule:
    def test_asks_for_the_rule_by_its_code_and_returns_the_explanation(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(RULE))

        info = make_client(network).explain_rule("br-de-15")

        assert network.urls[0] == "https://api.normapi.de/v1/rules/br-de-15"
        assert network.first.method == "GET"
        assert info == RULE

    def test_escapes_the_code_into_the_path(self, make_client: MakeClient) -> None:
        network = Network(json_response(RULE))

        make_client(network).explain_rule(" BR/../x ")

        assert network.urls[0] == "https://api.normapi.de/v1/rules/BR%2F..%2Fx"

    def test_escapes_the_way_encode_uri_component_does(self, make_client: MakeClient) -> None:
        network = Network(json_response(RULE))

        make_client(network).explain_rule("a b?c#d&e=f+g~h!i*j'k(l)mä")

        assert network.urls[0] == (
            "https://api.normapi.de/v1/rules/a%20b%3Fc%23d%26e%3Df%2Bg~h!i*j'k(l)m%C3%A4"
        )

    def test_resolves_to_none_for_a_code_no_rule_has(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "No explained rule has the code cvc-x."}, 404))

        assert make_client(network).explain_rule("cvc-x") is None

    def test_a_404_with_no_body_is_none_too(self, make_client: MakeClient) -> None:
        assert make_client(Network(empty_response(404))).explain_rule("cvc-x") is None

    def test_works_through_the_one_shot_function(self) -> None:
        network = Network(json_response({"detail": "none"}, 404))

        assert (
            normapi.explain_rule("cvc-x", http_client=httpx.Client(transport=network.transport))
            is None
        )

    def test_throws_on_a_shape_it_cannot_verify(self, make_client: MakeClient) -> None:
        network = Network(json_response({**RULE, "language": "es"}))

        with pytest.raises(NormapiError, match="unexpected response shape from the rules service"):
            make_client(network).explain_rule("BR-DE-15")

    def test_throws_on_a_rule_without_an_explanation(self, make_client: MakeClient) -> None:
        for body in ({"code": "BR-DE-15", "language": "en"}, {**RULE, "explanation": None}):
            with pytest.raises(NormapiError):
                make_client(Network(json_response(body))).explain_rule("BR-DE-15")

    def test_refuses_an_explanation_whose_link_is_not_https(self, make_client: MakeClient) -> None:
        network = Network(
            json_response({**RULE, "explanation": {**EXPLANATION, "url": "javascript:alert(1)"}})
        )

        with pytest.raises(NormapiError):
            make_client(network).explain_rule("BR-DE-15")

    def test_reports_a_rate_limit_as_such(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "slow down"}, 429, {"Retry-After": "12"}))

        with pytest.raises(RateLimitError) as caught:
            make_client(network).explain_rule("BR-DE-15")

        assert caught.value.retry_after_seconds == 12
        assert caught.value.detail == "slow down"


class TestApiKey:
    def test_is_sent_as_a_bearer_token(self, make_client: MakeClient) -> None:
        network = Network(json_response(RULE))

        make_client(network, api_key="nk_live_abc").explain_rule("BR-DE-15")

        assert network.first.headers["Authorization"] == "Bearer nk_live_abc"

    def test_reaches_the_one_shot_helpers_too(self) -> None:
        network = Network(json_response(RULE))

        normapi.explain_rule(
            "BR-DE-15",
            api_key="nk_live_abc",
            http_client=httpx.Client(transport=network.transport),
        )

        assert network.first.headers["Authorization"] == "Bearer nk_live_abc"

    def test_is_absent_when_none_is_configured(self, make_client: MakeClient) -> None:
        network = Network(json_response(RULE))

        make_client(network).explain_rule("BR-DE-15")

        assert "Authorization" not in network.first.headers

    def test_is_absent_when_empty(self, make_client: MakeClient) -> None:
        network = Network(json_response(RULE))

        make_client(network, api_key="").explain_rule("BR-DE-15")

        assert "Authorization" not in network.first.headers
