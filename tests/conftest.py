"""Shared helpers: a network that answers from a script, and both clients behind one door.

The network is the only thing replaced (``httpx.MockTransport``): everything the
package does on its side of it, the requests it builds and the way it reads what
comes back, is what the tests exercise.

``make_client`` is parametrised over the sync and the async client, so every
behaviour test that takes it runs against both. The async client is driven from
synchronous test code, one ``asyncio.run`` per call; ``test_async_native.py``
covers ``async with`` and ``async for`` as a caller writes them.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union, cast

import httpx
import pytest

from normapi import AsyncNormAPI, InvoiceInput, NormAPI

FIXTURES = Path(__file__).parent / "fixtures"

Responder = Callable[[], httpx.Response]


def load_parse_responses() -> Dict[str, Dict[str, Any]]:
    return cast(
        Dict[str, Dict[str, Any]],
        json.loads((FIXTURES / "parse-responses.json").read_text(encoding="utf-8")),
    )


class Network:
    """Answers each call with the next response (the last one again, after that).

    Remembers what it was asked, in ``requests``.
    """

    def __init__(self, *responses: Responder) -> None:
        self._responses = responses
        self.requests: List[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        index = min(len(self.requests), len(self._responses)) - 1
        return self._responses[index]()

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    @property
    def urls(self) -> List[str]:
        return [str(request.url) for request in self.requests]

    @property
    def first(self) -> httpx.Request:
        return self.requests[0]


def json_response(
    body: object, status: int = 200, headers: Optional[Dict[str, str]] = None
) -> Responder:
    def respond() -> httpx.Response:
        return httpx.Response(status, json=body, headers=headers)

    return respond


def document_response(
    content: Union[str, bytes] = "<Invoice/>",
    status: int = 200,
    headers: Optional[Dict[str, str]] = None,
) -> Responder:
    def respond() -> httpx.Response:
        return httpx.Response(status, content=content, headers=headers)

    return respond


def failing(error: Exception) -> Responder:
    """A network that is down: the call fails before any response exists."""

    def respond() -> httpx.Response:
        raise error

    return respond


def empty_response(status: int) -> Responder:
    def respond() -> httpx.Response:
        return httpx.Response(status)

    return respond


class _SyncView:
    """An ``AsyncNormAPI`` called from synchronous code, one event loop per call."""

    def __init__(self, client: AsyncNormAPI) -> None:
        self._client = client

    def __getattr__(self, name: str) -> Any:
        member = getattr(self._client, name)
        if name == "customers":

            def collect(**options: Any) -> Any:
                async def run() -> List[Any]:
                    return [row async for row in member(**options)]

                return iter(asyncio.run(run()))

            return collect

        def call(*args: Any, **options: Any) -> Any:
            return asyncio.run(member(*args, **options))

        return call


MakeClient = Callable[..., NormAPI]


@pytest.fixture(params=["sync", "async"])
def make_client(request: pytest.FixtureRequest) -> MakeClient:
    """``make_client(network, **options)``: a client on that network, sync or async.

    Typed as ``NormAPI``, whose methods the async one mirrors name for name.
    """
    mode = request.param

    def make(network: Network, **options: Any) -> NormAPI:
        if mode == "sync":
            return NormAPI(http_client=httpx.Client(transport=network.transport), **options)
        client = AsyncNormAPI(http_client=httpx.AsyncClient(transport=network.transport), **options)
        return cast(NormAPI, _SyncView(client))

    return make


# A business invoice: no buyer reference, no contact, no electronic addresses.
BUSINESS_INVOICE: InvoiceInput = {
    "invoiceNumber": "SM-2026-047",
    "issueDate": "2026-10-20",
    "currency": "EUR",
    "seller": {
        "name": "Studio Muster Grafikdesign",
        "vatId": "DE312456789",
        "address": {"city": "Freiburg im Breisgau", "postcode": "79098", "country": "DE"},
    },
    "buyer": {
        "name": "Beispiel Backstube GmbH",
        "address": {"city": "Freiburg im Breisgau", "postcode": "79104", "country": "DE"},
    },
    "payment": {"meansCode": "58", "iban": "DE31680501012345678901"},
    "lines": [
        {
            "name": "Logo",
            "quantity": 1,
            "unit": "C62",
            "unitPrice": "1200.00",
            "vatCategory": "S",
            "vatRate": 19,
        }
    ],
}

VALIDATION: Dict[str, Any] = {
    "acceptable": True,
    "wellFormed": True,
    "schemaValid": True,
    "schematronValid": True,
    "businessRulesEvaluated": True,
    "rulesetVersion": "v2026-01-31",
    "scenario": "EN16931 XRechnung (UBL Invoice)",
    "findings": [],
}
