"""What goes over the wire, and what does not: headers, bodies, timeouts, and the
things the TypeScript client deliberately leaves out (retries, idempotency keys).
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, List

import httpx
import pytest

import normapi
from normapi import (
    AsyncNormAPI,
    InvoiceInput,
    NormAPI,
    RateLimitError,
    ValidatorBusyError,
)

from .conftest import (
    BUSINESS_INVOICE,
    VALIDATION,
    MakeClient,
    Network,
    document_response,
    json_response,
)


class TestNoRetriesAndNoIdempotencyKeys:
    """The TypeScript client sends a call once and never sends an ``Idempotency-Key``.

    So does this one: a 429 or a 503 is raised for the caller to wait out, never
    retried behind its back, and a generation is never repeated on its own (it
    is counted).
    """

    def test_a_429_is_sent_once(self, make_client: MakeClient) -> None:
        network = Network(
            json_response({"detail": "slow"}, 429, {"Retry-After": "1"}),
            json_response(VALIDATION),
        )

        with pytest.raises(RateLimitError):
            make_client(network).validate("<Invoice/>")

        assert len(network.requests) == 1

    def test_a_503_is_sent_once(self, make_client: MakeClient) -> None:
        network = Network(
            json_response({"detail": "busy"}, 503, {"Retry-After": "1"}),
            json_response(VALIDATION),
        )

        with pytest.raises(ValidatorBusyError):
            make_client(network).validate("<Invoice/>")

        assert len(network.requests) == 1

    def test_a_500_on_generation_is_sent_once(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "oops"}, 500), document_response())

        with pytest.raises(normapi.NormapiError):
            make_client(network, api_key="nk").generate_invoice(BUSINESS_INVOICE)

        assert len(network.requests) == 1

    def test_no_call_sends_an_idempotency_key(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(),
            document_response(b"%PDF"),
            json_response(VALIDATION),
            json_response(
                {"month": "2026-10", "customers": [], "withoutCustomer": None, "nextCursor": None}
            ),
        )
        client = make_client(network, api_key="nk", customer="tenant-1")

        client.generate_invoice(BUSINESS_INVOICE)
        client.generate_invoice_pdf(BUSINESS_INVOICE)
        client.validate("<Invoice/>")
        client.list_customers()

        for request in network.requests:
            assert "Idempotency-Key" not in request.headers

    def test_the_client_has_no_retry_setting(self) -> None:
        with pytest.raises(TypeError):
            NormAPI(max_retries=2)  # type: ignore[call-arg]


class TestHeaders:
    def test_validate_sends_the_content_type_and_the_document_name(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate("<Invoice/>", document_name="invoice.xml")

        assert network.first.headers["Content-Type"] == "application/xml"
        assert network.first.headers["X-Document-Name"] == "invoice.xml"

    def test_a_pdf_goes_out_under_the_same_content_type_the_service_detects_it_itself(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate(b"%PDF-1.7\n\xff\xfe\x00")

        assert network.first.headers["Content-Type"] == "application/xml"
        assert network.first.content == b"%PDF-1.7\n\xff\xfe\x00"

    def test_a_document_name_with_umlauts_goes_out_as_latin_1_like_a_fetch_header(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate("<Invoice/>", document_name="Rechnung für März.xml")

        raw = dict(network.first.headers.raw)
        assert raw[b"X-Document-Name"] == "Rechnung für März.xml".encode("latin-1")

    def test_no_document_name_sends_no_header(self, make_client: MakeClient) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate("<Invoice/>")

        assert "X-Document-Name" not in network.first.headers

    def test_an_explain_rule_call_sends_no_content_type(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "none"}, 404))

        make_client(network).explain_rule("X")

        assert "Content-Type" not in network.first.headers

    def test_all_configured_headers_go_together(self, make_client: MakeClient) -> None:
        network = Network(document_response())

        make_client(network, api_key="nk_live_x", language="fr", customer="t-1").generate_invoice(
            BUSINESS_INVOICE
        )

        headers = network.first.headers
        assert headers["Authorization"] == "Bearer nk_live_x"
        assert headers["Accept-Language"] == "fr"
        assert headers["X-Normapi-Customer"] == "t-1"
        assert headers["Content-Type"] == "application/json"


class TestBodies:
    def test_text_goes_out_as_utf_8(self, make_client: MakeClient) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate("<Rechnung>Überweisung</Rechnung>")

        assert network.first.content == "<Rechnung>Überweisung</Rechnung>".encode()

    def test_the_invoice_is_sent_as_compact_json(self, make_client: MakeClient) -> None:
        network = Network(document_response())

        make_client(network).generate_invoice(BUSINESS_INVOICE)

        assert b", " not in network.first.content and b": " not in network.first.content
        assert json.loads(network.first.content) == BUSINESS_INVOICE

    def test_a_decimal_goes_out_as_the_text_of_its_value(self, make_client: MakeClient) -> None:
        invoice: InvoiceInput = {
            **BUSINESS_INVOICE,
            "prepaidAmount": Decimal("0.10"),
            "lines": [
                {
                    "name": "Logo",
                    "quantity": Decimal("3"),
                    "unit": "C62",
                    "unitPrice": Decimal("199.90"),
                    "vatCategory": "S",
                    "vatRate": Decimal("1E+1"),
                }
            ],
        }
        network = Network(document_response())

        make_client(network).generate_invoice(invoice)

        body = json.loads(network.first.content)
        assert body["prepaidAmount"] == "0.10"
        assert body["lines"][0]["quantity"] == "3"
        assert body["lines"][0]["unitPrice"] == "199.90"
        assert body["lines"][0]["vatRate"] == "10"

    def test_a_decimal_that_is_no_number_is_refused_before_anything_is_sent(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response())

        with pytest.raises(ValueError, match="cannot be sent as an amount"):
            make_client(network).generate_invoice(
                {**BUSINESS_INVOICE, "prepaidAmount": Decimal("NaN")}
            )
        assert network.requests == []

    def test_a_float_that_is_no_number_is_refused_before_anything_is_sent(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response())

        with pytest.raises(ValueError):
            make_client(network).generate_invoice(
                {**BUSINESS_INVOICE, "prepaidAmount": float("nan")}
            )
        assert network.requests == []

    def test_a_value_json_cannot_carry_is_refused_before_anything_is_sent(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response())
        invoice: Any = {**BUSINESS_INVOICE, "note": object()}

        with pytest.raises(TypeError):
            make_client(network).generate_invoice(invoice)
        assert network.requests == []

    def test_tuples_are_lists_to_json(self, make_client: MakeClient) -> None:
        network = Network(document_response())
        lines = tuple(BUSINESS_INVOICE["lines"])

        make_client(network).generate_invoice({**BUSINESS_INVOICE, "lines": lines})

        assert json.loads(network.first.content)["lines"] == list(lines)


class TestUrls:
    def test_the_base_url_loses_its_trailing_slashes(self, make_client: MakeClient) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network, base_url="https://api.example.com///").validate("<Invoice/>")

        assert network.urls[0] == "https://api.example.com/v1/validate"

    def test_a_base_url_with_a_path_keeps_it(self, make_client: MakeClient) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network, base_url="https://example.com/normapi/").validate("<Invoice/>")

        assert network.urls[0] == "https://example.com/normapi/v1/validate"

    def test_query_values_are_encoded_the_way_url_search_params_does(
        self, make_client: MakeClient
    ) -> None:
        network = Network(
            json_response(
                {"month": "m", "customers": [], "withoutCustomer": None, "nextCursor": None}
            )
        )

        make_client(network, api_key="nk").list_customers(cursor="a b~c*d&e=f/g+hä")

        assert (
            network.urls[0]
            == "https://api.normapi.de/v1/customers?cursor=a+b%7Ec*d%26e%3Df%2Fg%2Bh%C3%A4"
        )


class TestTimeouts:
    def test_this_packages_own_client_waits_sixty_seconds_a_phase(self) -> None:
        client = NormAPI()

        assert client._http.timeout == httpx.Timeout(60.0)
        client.close()

    def test_the_timeout_option_sets_it(self) -> None:
        client = NormAPI(timeout=7)

        assert client._http.timeout == httpx.Timeout(7)
        client.close()

    def test_a_call_can_set_its_own(self, make_client: MakeClient) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate("<Invoice/>", timeout=3)

        assert network.first.extensions["timeout"] == {
            "connect": 3,
            "read": 3,
            "write": 3,
            "pool": 3,
        }

    def test_a_call_without_one_leaves_the_clients(self) -> None:
        network = Network(json_response(VALIDATION))
        client = NormAPI(http_client=httpx.Client(transport=network.transport, timeout=11))

        client.validate("<Invoice/>")

        assert network.first.extensions["timeout"]["read"] == 11

    def test_none_means_no_timeout(self, make_client: MakeClient) -> None:
        network = Network(json_response(VALIDATION))

        make_client(network).validate("<Invoice/>", timeout=None)

        assert network.first.extensions["timeout"]["read"] is None


class TestClientLifecycle:
    def test_a_client_it_made_is_closed_with_it(self) -> None:
        with NormAPI() as client:
            http = client._http
            assert not http.is_closed

        assert http.is_closed

    def test_a_client_you_passed_stays_open(self) -> None:
        http = httpx.Client(transport=Network(json_response(VALIDATION)).transport)

        with NormAPI(http_client=http) as client:
            client.validate("<Invoice/>")

        assert not http.is_closed
        http.close()

    def test_the_one_shot_functions_close_the_client_they_make(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        made: List[httpx.Client] = []
        real = httpx.Client

        def spy(*args: Any, **kwargs: Any) -> httpx.Client:
            client = real(*args, transport=Network(json_response(VALIDATION)).transport, **kwargs)
            made.append(client)
            return client

        monkeypatch.setattr(httpx, "Client", spy)

        normapi.validate("<Invoice/>")

        assert len(made) == 1 and made[0].is_closed

    def test_the_async_client_closes_the_same_way(self) -> None:
        import asyncio

        async def scenario() -> None:
            async with AsyncNormAPI() as client:
                http = client._http
                assert not http.is_closed
            assert http.is_closed

            own = httpx.AsyncClient(transport=Network(json_response(VALIDATION)).transport)
            async with AsyncNormAPI(http_client=own) as client:
                await client.validate("<Invoice/>")
            assert not own.is_closed
            await own.aclose()

        asyncio.run(scenario())


def test_a_dict_of_options_cannot_leak_a_customer_into_the_customers_endpoints(
    make_client: MakeClient,
) -> None:
    network = Network(
        json_response({"customer": "t", "monthlyInvoices": 5}), json_response({}, 404)
    )
    client = make_client(network, api_key="nk", customer="tenant-42")

    client.set_customer_allowance("t", 5)
    with pytest.raises(normapi.NormapiError):
        client.get_customer("t")

    for request in network.requests:
        assert "X-Normapi-Customer" not in request.headers
