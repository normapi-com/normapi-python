"""The customers of software that invoices on their behalf: the header on every
counted call, the counts, and the ceilings. Ported from the TypeScript client's
customers.test.mjs; each test runs against the sync and the async client.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

import httpx
import pytest

import normapi
from normapi import (
    CustomerQuotaExceededError,
    InvoiceInput,
    NormapiError,
    RateLimitError,
)

from .conftest import (
    VALIDATION,
    MakeClient,
    Network,
    document_response,
    empty_response,
    json_response,
)

INVOICE: InvoiceInput = {
    "invoiceNumber": "RE-2026-0815",
    "issueDate": "2026-10-23",
    "currency": "EUR",
    "seller": {
        "name": "Muster GmbH",
        "vatId": "DE123456789",
        "address": {"city": "Berlin", "postcode": "10115", "country": "DE"},
    },
    "buyer": {
        "name": "Beispiel AG",
        "address": {"city": "Hamburg", "postcode": "20095", "country": "DE"},
    },
    "payment": {"meansCode": "58", "iban": "DE02120300000000202051"},
    "lines": [
        {
            "name": "Lizenz",
            "quantity": 1,
            "unit": "C62",
            "unitPrice": "199.00",
            "vatCategory": "S",
            "vatRate": 19,
        }
    ],
}

PAGE: Dict[str, Any] = {
    "month": "2026-10",
    "customers": [
        {
            "customer": "tenant-42",
            "generated": 418,
            "refused": 3,
            "calls": {"generate": 421, "validate": 96},
            "monthlyInvoices": 500,
        },
        {
            "customer": "tenant-7",
            "generated": 97,
            "refused": 0,
            "calls": {"generate": 97},
            "monthlyInvoices": None,
        },
    ],
    "withoutCustomer": {"generated": 12, "refused": 1, "calls": {"generate": 13, "validate": 40}},
    "nextCursor": None,
}


class TestTheCustomerHeader:
    def test_is_sent_with_every_counted_call_of_a_client_that_names_one(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response(), json_response(VALIDATION), document_response())
        client = make_client(network, api_key="nk_test", customer="tenant-42")

        client.generate_invoice(INVOICE)
        client.validate("<Invoice/>")
        client.generate_invoice_pdf(INVOICE)

        assert len(network.requests) == 3
        for request in network.requests:
            assert request.headers["X-Normapi-Customer"] == "tenant-42"

    def test_is_not_sent_by_a_client_that_names_none(self, make_client: MakeClient) -> None:
        network = Network(document_response())

        make_client(network, api_key="nk_test").generate_invoice(INVOICE)

        assert "X-Normapi-Customer" not in network.first.headers

    def test_takes_the_calls_own_customer_over_the_clients_and_none_for_none(
        self, make_client: MakeClient
    ) -> None:
        network = Network(document_response(), document_response())
        client = make_client(network, api_key="nk_test", customer="tenant-42")

        client.generate_invoice(INVOICE, customer="tenant-7")
        client.generate_invoice(INVOICE, customer=None)

        assert network.requests[0].headers["X-Normapi-Customer"] == "tenant-7"
        assert "X-Normapi-Customer" not in network.requests[1].headers

    def test_an_empty_customer_is_none(self, make_client: MakeClient) -> None:
        network = Network(document_response())

        make_client(network, api_key="nk_test", customer="").generate_invoice(INVOICE)

        assert "X-Normapi-Customer" not in network.first.headers

    def test_reaches_the_one_shot_functions_too(self) -> None:
        network = Network(document_response(headers={"X-Normapi-Customer": "tenant-42"}))

        result = normapi.generate_invoice(
            INVOICE,
            api_key="nk_test",
            customer="tenant-42",
            http_client=httpx.Client(transport=network.transport),
        )

        assert network.first.headers["X-Normapi-Customer"] == "tenant-42"
        assert result["customer"] == "tenant-42"

    def test_reads_the_customer_and_its_ceiling_off_a_generation(
        self, make_client: MakeClient
    ) -> None:
        network = Network(
            document_response(
                headers={
                    "X-Normapi-Customer": "tenant-42",
                    "X-Normapi-Customer-Used": "418",
                    "X-Normapi-Customer-Limit": "500",
                }
            ),
            document_response(),
        )
        client = make_client(network, api_key="nk_test", customer="tenant-42")

        capped = client.generate_invoice(INVOICE)
        plain = client.generate_invoice(INVOICE)

        assert capped["customer"] == "tenant-42"
        assert capped["customerQuota"] == {"used": 418, "limit": 500}
        assert plain["customer"] is None
        assert plain["customerQuota"] is None

    def test_reads_the_ceiling_off_a_pdf_too(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(
                b"%PDF",
                headers={
                    "X-Normapi-Customer": "tenant-42",
                    "X-Normapi-Customer-Used": "1",
                    "X-Normapi-Customer-Limit": "2",
                },
            )
        )

        result = make_client(network, api_key="nk_test").generate_invoice_pdf(INVOICE)

        assert result["customerQuota"] == {"used": 1, "limit": 2}

    def test_a_half_stated_ceiling_is_none(self, make_client: MakeClient) -> None:
        network = Network(
            document_response(headers={"X-Normapi-Customer-Used": "418"}),
            document_response(
                headers={"X-Normapi-Customer-Used": "n/a", "X-Normapi-Customer-Limit": "500"}
            ),
        )
        client = make_client(network, api_key="nk_test")

        assert client.generate_invoice(INVOICE)["customerQuota"] is None
        assert client.generate_invoice(INVOICE)["customerQuota"] is None


class TestACustomerAtItsCeiling:
    def test_is_its_own_error_not_a_rate_limit_to_wait_out(self, make_client: MakeClient) -> None:
        network = Network(
            json_response(
                {
                    "type": "https://normapi.de/problems/customer-quota-exceeded",
                    "title": "Monthly ceiling for this customer reached",
                    "status": 429,
                    "detail": "Customer tenant-42 generated its 500 invoices of this month.",
                    "customer": "tenant-42",
                    "used": 500,
                    "limit": 500,
                    "resetsAt": "2026-11-01T00:00:00Z",
                },
                429,
                {"Retry-After": "736000"},
            )
        )
        client = make_client(network, api_key="nk_test", customer="tenant-42")

        with pytest.raises(CustomerQuotaExceededError) as caught:
            client.generate_invoice(INVOICE)

        error = caught.value
        assert not isinstance(error, RateLimitError)
        assert isinstance(error, NormapiError)
        assert error.status == 429
        assert error.customer == "tenant-42"
        assert error.used == 500
        assert error.limit == 500
        assert error.resets_at == datetime(2026, 11, 1, tzinfo=timezone.utc)
        assert error.retry_after_seconds == 736000
        assert error.detail == "Customer tenant-42 generated its 500 invoices of this month."
        assert str(error) == "customer ceiling reached"

    def test_leaves_the_per_minute_429_a_rate_limit_error(self, make_client: MakeClient) -> None:
        network = Network(
            json_response(
                {
                    "type": "https://normapi.de/problems/rate-limited",
                    "title": "Too many requests",
                    "status": 429,
                },
                429,
                {"Retry-After": "3"},
            )
        )

        with pytest.raises(RateLimitError) as caught:
            make_client(network, api_key="nk_test").generate_invoice(INVOICE)

        assert caught.value.retry_after_seconds == 3

    def test_a_ceiling_problem_without_a_reset_time_has_none(self, make_client: MakeClient) -> None:
        network = Network(
            json_response(
                {
                    "type": "https://normapi.de/problems/customer-quota-exceeded",
                    "customer": "tenant-42",
                    "used": 5,
                    "limit": 5,
                },
                429,
            )
        )

        with pytest.raises(CustomerQuotaExceededError) as caught:
            make_client(network, api_key="nk_test").generate_invoice(INVOICE)

        assert caught.value.resets_at is None
        assert caught.value.retry_after_seconds == 5


class TestListCustomers:
    def test_reads_a_page_sending_the_month_the_page_size_and_the_cursor(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(PAGE))

        result = make_client(network, api_key="nk_test").list_customers(
            month="2026-10", limit=2, cursor="NDE4OnRlbmFudC00Mg"
        )

        assert network.urls[0] == (
            "https://api.normapi.de/v1/customers?month=2026-10&limit=2&cursor=NDE4OnRlbmFudC00Mg"
        )
        assert network.first.method == "GET"
        assert result == PAGE

    def test_never_names_a_customer_in_the_header_whatever_the_client_names(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(PAGE))

        make_client(network, api_key="nk_test", customer="tenant-42").list_customers()

        assert network.urls[0] == "https://api.normapi.de/v1/customers"
        assert "X-Normapi-Customer" not in network.first.headers
        assert network.first.headers["Authorization"] == "Bearer nk_test"

    def test_refuses_a_body_that_is_not_a_page(self, make_client: MakeClient) -> None:
        network = Network(json_response({"month": "2026-10", "customers": [{"customer": "x"}]}))

        with pytest.raises(NormapiError, match="unexpected response shape"):
            make_client(network, api_key="nk_test").list_customers()

    def test_walks_every_page_with_customers(self, make_client: MakeClient) -> None:
        first = {**PAGE, "customers": [PAGE["customers"][0]], "nextCursor": "b"}
        second = {**PAGE, "customers": [PAGE["customers"][1]], "nextCursor": None}
        network = Network(json_response(first), json_response(second))

        rows = list(make_client(network, api_key="nk_test").customers(month="2026-10"))

        assert [row["customer"] for row in rows] == ["tenant-42", "tenant-7"]
        assert network.urls[1] == "https://api.normapi.de/v1/customers?month=2026-10&cursor=b"

    def test_passes_the_page_size_on_to_every_page(self, make_client: MakeClient) -> None:
        first = {**PAGE, "nextCursor": "b"}
        network = Network(json_response(first), json_response(PAGE))

        list(make_client(network, api_key="nk_test").customers(limit=2))

        assert network.urls == [
            "https://api.normapi.de/v1/customers?limit=2",
            "https://api.normapi.de/v1/customers?limit=2&cursor=b",
        ]

    def test_stops_when_the_service_hands_the_same_cursor_back(
        self, make_client: MakeClient
    ) -> None:
        looping = {**PAGE, "nextCursor": "same"}
        network = Network(json_response(looping))

        rows = list(make_client(network, api_key="nk_test").customers())

        assert len(network.requests) == 2
        assert len(rows) == 4

    def test_throws_the_services_refusal_with_its_detail(self, make_client: MakeClient) -> None:
        network = Network(
            json_response(
                {
                    "type": "https://normapi.de/problems/account-required",
                    "title": "Key without an account",
                    "status": 403,
                    "detail": "Customers belong to an account, and this key has none.",
                },
                403,
            )
        )

        with pytest.raises(NormapiError) as caught:
            make_client(network, api_key="nk_test").list_customers()

        assert caught.value.status == 403
        assert "belong to an account" in caught.value.detail


class TestOneCustomerAndItsCeiling:
    def test_reads_one_customer_the_reference_encoded_into_the_path(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(PAGE["customers"][0]))

        result = make_client(network, api_key="nk_test").get_customer("tenant:42", month="2026-09")

        assert network.urls[0] == "https://api.normapi.de/v1/customers/tenant%3A42?month=2026-09"
        assert result["generated"] == 418

    def test_sets_a_ceiling(self, make_client: MakeClient) -> None:
        network = Network(json_response({"customer": "tenant-42", "monthlyInvoices": 500}))

        result = make_client(network, api_key="nk_test").set_customer_allowance("tenant-42", 500)

        assert network.urls[0] == "https://api.normapi.de/v1/customers/tenant-42/allowance"
        assert network.first.method == "PUT"
        assert network.first.headers["Content-Type"] == "application/json"
        assert network.first.content == b'{"monthlyInvoices":500}'
        assert result == {"customer": "tenant-42", "monthlyInvoices": 500}

    def test_removes_a_ceiling_on_a_204(self, make_client: MakeClient) -> None:
        network = Network(empty_response(204))

        make_client(network, api_key="nk_test").clear_customer_allowance("tenant-42")

        assert network.first.method == "DELETE"
        assert network.first.content == b""
        assert "Content-Type" not in network.first.headers

    def test_throws_when_a_customers_own_key_tries_to_move_its_ceiling(
        self, make_client: MakeClient
    ) -> None:
        network = Network(
            json_response(
                {
                    "type": "https://normapi.de/problems/customer-bound-key",
                    "title": "Not permitted with a customer’s key",
                    "status": 403,
                    "detail": "A customer's own key cannot change a ceiling.",
                },
                403,
            )
        )

        with pytest.raises(NormapiError) as caught:
            make_client(network, api_key="nk_bound").set_customer_allowance("tenant-42", 1000)

        assert caught.value.status == 403
        assert "cannot change a ceiling" in caught.value.detail

    def test_refuses_an_allowance_answer_of_another_shape(self, make_client: MakeClient) -> None:
        network = Network(json_response({"customer": "tenant-42"}))

        with pytest.raises(NormapiError, match="unexpected response shape"):
            make_client(network, api_key="nk_test").set_customer_allowance("tenant-42", 5)

    def test_refuses_a_customer_answer_of_another_shape(self, make_client: MakeClient) -> None:
        network = Network(json_response({"customer": "tenant-42", "generated": "many"}))

        with pytest.raises(NormapiError, match="unexpected response shape"):
            make_client(network, api_key="nk_test").get_customer("tenant-42")
