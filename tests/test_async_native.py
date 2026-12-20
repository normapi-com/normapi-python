"""``AsyncNormAPI`` as an application writes it: ``async with``, ``async for``, tasks."""

from __future__ import annotations

import asyncio
from typing import List

import httpx
import pytest

from normapi import AsyncNormAPI, CustomerMonth, NormapiError, RateLimitError

from .conftest import BUSINESS_INVOICE, VALIDATION, Network, document_response, json_response

ROW = {"customer": "tenant-42", "generated": 1, "refused": 0, "calls": {}, "monthlyInvoices": None}
PAGE = {"month": "2026-10", "customers": [ROW], "withoutCustomer": None, "nextCursor": None}


def run_in_context(network: Network, **options: object) -> AsyncNormAPI:
    return AsyncNormAPI(http_client=httpx.AsyncClient(transport=network.transport), **options)  # type: ignore[arg-type]


def test_validates_inside_an_async_with() -> None:
    async def scenario() -> None:
        network = Network(json_response(VALIDATION))
        async with AsyncNormAPI(
            http_client=httpx.AsyncClient(transport=network.transport)
        ) as client:
            result = await client.validate("<Invoice/>")
        assert result["acceptable"] is True

    asyncio.run(scenario())


def test_walks_the_customers_with_async_for() -> None:
    async def scenario() -> None:
        network = Network(
            json_response({**PAGE, "nextCursor": "b"}),
            json_response({**PAGE, "customers": [{**ROW, "customer": "tenant-7"}]}),
        )
        client = run_in_context(network, api_key="nk")

        rows: List[CustomerMonth] = [row async for row in client.customers(month="2026-10")]

        assert [row["customer"] for row in rows] == ["tenant-42", "tenant-7"]
        assert network.urls[1] == "https://api.normapi.de/v1/customers?month=2026-10&cursor=b"

    asyncio.run(scenario())


def test_stops_asking_when_the_loop_is_left_early() -> None:
    async def scenario() -> None:
        network = Network(json_response({**PAGE, "nextCursor": "b"}))
        client = run_in_context(network, api_key="nk")

        async for _row in client.customers():
            break

        assert len(network.requests) == 1

    asyncio.run(scenario())


def test_many_calls_in_flight_at_once_each_get_their_own_answer() -> None:
    async def scenario() -> None:
        def answer(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, content=f"<Invoice>{request.url.params.get('syntax')}</Invoice>"
            )

        client = AsyncNormAPI(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)), api_key="nk"
        )

        results = await asyncio.gather(
            client.generate_invoice(BUSINESS_INVOICE, syntax="ubl"),
            client.generate_invoice(BUSINESS_INVOICE, syntax="cii"),
        )

        assert [result["xml"] for result in results] == [
            "<Invoice>ubl</Invoice>",
            "<Invoice>cii</Invoice>",
        ]

    asyncio.run(scenario())


def test_errors_are_the_same_classes_as_in_the_blocking_client() -> None:
    async def scenario() -> None:
        network = Network(json_response({"detail": "slow"}, 429, {"Retry-After": "4"}))
        client = run_in_context(network)

        with pytest.raises(RateLimitError) as caught:
            await client.validate("<Invoice/>")

        assert isinstance(caught.value, NormapiError)
        assert caught.value.retry_after_seconds == 4

    asyncio.run(scenario())


def test_cancelling_the_task_cancels_the_call() -> None:
    async def scenario() -> None:
        started = asyncio.Event()

        async def slow(request: httpx.Request) -> httpx.Response:
            started.set()
            await asyncio.sleep(30)
            return httpx.Response(200, json=VALIDATION)

        client = AsyncNormAPI(http_client=httpx.AsyncClient(transport=httpx.MockTransport(slow)))
        task = asyncio.ensure_future(client.validate("<Invoice/>"))
        await started.wait()

        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_a_generation_returns_bytes_for_a_pdf() -> None:
    async def scenario() -> None:
        network = Network(document_response(b"%PDF-1.7\xff"))
        client = run_in_context(network, api_key="nk")

        result = await client.generate_invoice_pdf(BUSINESS_INVOICE, profile="en16931")

        assert result["pdf"] == b"%PDF-1.7\xff"
        assert (
            network.urls[0] == "https://api.normapi.de/v1/invoices?syntax=zugferd&profile=en16931"
        )

    asyncio.run(scenario())
