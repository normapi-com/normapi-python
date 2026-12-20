"""Error parsing: the problem+json fields, ``Retry-After``, and what each status becomes."""

from __future__ import annotations

import pickle
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

import httpx
import pytest

from normapi import (
    CustomerQuotaExceededError,
    InvoiceNotPermittedError,
    NormapiError,
    RateLimitError,
    ValidatorBusyError,
)
from normapi._core import parse_instant, parse_int, retry_after_seconds

from .conftest import (
    BUSINESS_INVOICE,
    MakeClient,
    Network,
    document_response,
    empty_response,
    failing,
    json_response,
)

QUOTA = {
    "type": "https://normapi.de/problems/customer-quota-exceeded",
    "customer": "tenant-42",
    "used": 500,
    "limit": 500,
}


def raised(make_client: MakeClient, network: Network, call: str = "validate") -> NormapiError:
    client = make_client(network, api_key="nk_test")
    with pytest.raises(NormapiError) as caught:
        if call == "validate":
            client.validate("<Invoice/>")
        else:
            client.generate_invoice(BUSINESS_INVOICE)
    return caught.value


class TestWhatEachStatusBecomes:
    def test_503_is_the_validator_being_busy(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "All slots busy."}, 503, {"Retry-After": "2"}))

        error = raised(make_client, network)

        assert isinstance(error, ValidatorBusyError)
        assert error.status == 503
        assert error.retry_after_seconds == 2
        assert error.detail == "All slots busy."
        assert str(error) == "validator at capacity"

    def test_429_is_a_rate_limit(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "Slow down."}, 429, {"Retry-After": "30"}))

        error = raised(make_client, network)

        assert isinstance(error, RateLimitError)
        assert error.status == 429
        assert error.retry_after_seconds == 30
        assert str(error) == "rate limit exceeded"

    def test_another_status_is_a_plain_error_whose_message_is_the_detail(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response({"detail": "The request body is empty."}, 400))

        error = raised(make_client, network)

        assert type(error) is NormapiError
        assert error.status == 400
        assert error.detail == "The request body is empty."
        assert str(error) == "The request body is empty."
        assert error.message == "The request body is empty."

    @pytest.mark.parametrize(
        "respond",
        [
            pytest.param(empty_response(500), id="no body"),
            pytest.param(document_response("<html>Bad gateway</html>", 500), id="html"),
            pytest.param(json_response(["a list"], 500), id="a list"),
            pytest.param(json_response({"detail": 7}, 500), id="a detail that is no text"),
            pytest.param(json_response({"title": "No detail"}, 500), id="no detail"),
        ],
    )
    def test_without_a_detail_the_message_names_the_status(
        self, make_client: MakeClient, respond: Callable[[], httpx.Response]
    ) -> None:
        error = raised(make_client, Network(respond))

        assert error.status == 500
        assert error.detail == ""
        assert str(error) == "request failed with status 500"

    def test_401_402_413_and_the_like_keep_their_status_and_detail(
        self, make_client: MakeClient
    ) -> None:
        for status in (401, 402, 409, 413, 415):
            network = Network(json_response({"detail": f"detail {status}"}, status))

            error = raised(make_client, network, "generate")

            assert (error.status, error.detail) == (status, f"detail {status}")

    def test_a_validate_422_with_findings_is_not_an_invoice_not_permitted_error(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response({"detail": "d", "findings": []}, 422))

        error = raised(make_client, network, "validate")

        assert type(error) is NormapiError

    def test_a_generation_422_with_findings_is(self, make_client: MakeClient) -> None:
        network = Network(json_response({"detail": "d", "findings": []}, 422))

        error = raised(make_client, network, "generate")

        assert isinstance(error, InvoiceNotPermittedError)
        assert error.findings == []
        assert error.fields == []

    def test_a_customer_quota_problem_on_another_status_is_not_a_quota_error(
        self, make_client: MakeClient
    ) -> None:
        network = Network(json_response(QUOTA, 400))

        assert type(raised(make_client, network)) is NormapiError

    def test_a_429_whose_problem_misses_a_field_is_a_rate_limit(
        self, make_client: MakeClient
    ) -> None:
        for broken in (
            {**QUOTA, "customer": 7},
            {**QUOTA, "used": "500"},
            {**QUOTA, "limit": None},
            {**QUOTA, "type": "https://normapi.de/problems/rate-limited"},
        ):
            error = raised(make_client, Network(json_response(broken, 429)))

            assert isinstance(error, RateLimitError)
            assert not isinstance(error, CustomerQuotaExceededError)


class TestRetryAfter:
    @pytest.mark.parametrize(
        ("header", "seconds"),
        [
            (None, 5),
            ("12", 12),
            (" 7 ", 7),
            ("12abc", 12),
            ("0", 5),
            ("-3", 5),
            ("soon", 5),
            ("", 5),
            ("Wed, 21 Oct 2026 07:28:00 GMT", 5),
            ("736000", 736000),
        ],
    )
    def test_reads_the_header_the_way_parse_int_does_and_falls_back_to_five(
        self, header: Optional[str], seconds: int
    ) -> None:
        headers = {} if header is None else {"Retry-After": header}

        assert retry_after_seconds(httpx.Response(429, headers=headers)) == seconds


class TestResetsAt:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("2026-11-01T00:00:00Z", datetime(2026, 11, 1, tzinfo=timezone.utc)),
            ("2026-11-01T00:00:00z", datetime(2026, 11, 1, tzinfo=timezone.utc)),
            ("2026-11-01T00:00:00", datetime(2026, 11, 1, tzinfo=timezone.utc)),
            ("2026-11-01T00:00Z", datetime(2026, 11, 1, tzinfo=timezone.utc)),
            ("2026-11-01", datetime(2026, 11, 1, tzinfo=timezone.utc)),
            (
                "2026-11-01T00:00:00.123456789Z",
                datetime(2026, 11, 1, 0, 0, 0, 123456, tzinfo=timezone.utc),
            ),
            (
                "2026-11-01T01:00:00+01:00",
                datetime(2026, 11, 1, 1, tzinfo=timezone(timedelta(hours=1))),
            ),
            (
                "2026-11-01T01:00:00+0100",
                datetime(2026, 11, 1, 1, tzinfo=timezone(timedelta(hours=1))),
            ),
            (
                "2026-10-31T19:00:00-05",
                datetime(2026, 10, 31, 19, tzinfo=timezone(timedelta(hours=-5))),
            ),
            ("tomorrow", None),
            ("2026-13-01T00:00:00Z", None),
            ("2026-02-30", None),
            ("", None),
        ],
    )
    def test_reads_an_iso_instant_or_is_none(self, text: str, expected: Optional[datetime]) -> None:
        assert parse_instant(text) == expected

    def test_the_same_instant_in_any_offset_is_equal(self) -> None:
        assert parse_instant("2026-11-01T01:00:00+01:00") == parse_instant("2026-11-01T00:00:00Z")

    @pytest.mark.parametrize("resets_at", ["not a date", 20261101, None])
    def test_an_unreadable_reset_time_costs_only_the_reset_time(
        self, make_client: MakeClient, resets_at: object
    ) -> None:
        network = Network(json_response({**QUOTA, "resetsAt": resets_at}, 429))

        error = raised(make_client, network, "generate")

        assert isinstance(error, CustomerQuotaExceededError)
        assert error.resets_at is None
        assert (error.customer, error.used, error.limit) == ("tenant-42", 500, 500)


class TestParseInt:
    @pytest.mark.parametrize(
        ("text", "number"),
        [("12", 12), ("  12", 12), ("+5", 5), ("-5", -5), ("12.9", 12), ("x12", None), ("", None)],
    )
    def test_is_number_parse_int(self, text: str, number: Optional[int]) -> None:
        assert parse_int(text) == number


class TestErrorsAreOrdinaryExceptions:
    def test_carry_their_fields_and_survive_a_pickle(self) -> None:
        finding: Dict[str, Any] = {
            "code": "BR-DE-16",
            "severity": "ERROR",
            "text": "t",
            "origin": "SCHEMATRON",
            "location": None,
            "line": None,
            "column": None,
            "test": None,
            "explanation": None,
            "fields": ["seller.vatId"],
        }
        errors = [
            NormapiError("boom", 500, "detail"),
            RateLimitError("slow", 9),
            ValidatorBusyError("busy", 4),
            CustomerQuotaExceededError(
                "full", "tenant-1", 3, 3, datetime(2026, 11, 1, tzinfo=timezone.utc), 99
            ),
            InvoiceNotPermittedError("refused", [finding], "v1"),  # type: ignore[list-item]
        ]

        for error in errors:
            copy = pickle.loads(pickle.dumps(error))

            assert type(copy) is type(error)
            assert str(copy) == str(error)
            assert copy.status == error.status
            assert copy.detail == error.detail
            assert vars(copy).keys() == vars(error).keys()

        assert pickle.loads(pickle.dumps(errors[3])).resets_at == errors[3].resets_at  # type: ignore[attr-defined]
        assert pickle.loads(pickle.dumps(errors[4])).fields == ["seller.vatId"]

    def test_all_derive_from_normapi_error(self) -> None:
        for kind in (
            RateLimitError,
            ValidatorBusyError,
            CustomerQuotaExceededError,
            InvoiceNotPermittedError,
        ):
            assert issubclass(kind, NormapiError)
            assert issubclass(kind, Exception)
        assert not issubclass(CustomerQuotaExceededError, RateLimitError)


class TestWhatIsNotTranslated:
    def test_a_network_failure_comes_through_as_the_httpx_error(
        self, make_client: MakeClient
    ) -> None:
        client = make_client(Network(failing(httpx.ConnectError("no route"))), api_key="nk")

        with pytest.raises(httpx.ConnectError):
            client.validate("<Invoice/>")

    def test_a_timeout_comes_through_as_the_httpx_error(self, make_client: MakeClient) -> None:
        client = make_client(Network(failing(httpx.ReadTimeout("too slow"))))

        with pytest.raises(httpx.ReadTimeout):
            client.generate_invoice(BUSINESS_INVOICE)
