"""``NormAPI`` and ``AsyncNormAPI`` are one client in two colours.

Both ask the same core for their requests and read answers with it, so they cannot
drift in what they send or what they return; these tests hold them to that, and
to the same signatures.
"""

from __future__ import annotations

import asyncio
import inspect
from typing import Any, Callable, Dict, List, Tuple

import httpx
import pytest

from normapi import AsyncNormAPI, NormAPI, NormapiError

from .conftest import (
    BUSINESS_INVOICE,
    VALIDATION,
    Network,
    Responder,
    document_response,
    json_response,
    load_parse_responses,
)

PARSE = load_parse_responses()["21-kartenzahlung-cii"]
RULE = {
    "code": "BR-DE-15",
    "language": "en",
    "explanation": {"meaning": "m", "cause": "c", "fix": "f", "url": "https://normapi.com/x"},
}
PAGE: Dict[str, Any] = {
    "month": "2026-10",
    "customers": [],
    "withoutCustomer": None,
    "nextCursor": None,
}

Case = Tuple[str, List[Responder], Callable[[Any], Any]]

CASES: List[Case] = [
    ("validate", [json_response(VALIDATION)], lambda c: c.validate("<I/>", document_name="a.xml")),
    (
        "validate with the French rules",
        [json_response({**VALIDATION, "rules": "france", "notChecked": ["siren-status"]})],
        lambda c: c.validate(b"%PDF", rules="france", customer="t-9"),
    ),
    (
        "validate_report",
        [
            document_response(
                b"%PDF\xff",
                headers={
                    "Content-Type": "application/pdf",
                    "X-Normapi-Acceptable": "false",
                    "X-Normapi-Ruleset": "v1",
                },
            )
        ],
        lambda c: c.validate_report("<I/>", document_name="ä.xml", language="fr", pdf="check"),
    ),
    ("parse", [json_response(PARSE)], lambda c: c.parse("<I/>", validate=True)),
    ("explain_rule", [json_response(RULE)], lambda c: c.explain_rule(" br-de-15 ")),
    (
        "explain_rule, unknown",
        [json_response({"detail": "none"}, 404)],
        lambda c: c.explain_rule("cvc-x"),
    ),
    (
        "generate_invoice",
        [
            document_response(
                headers={"X-Normapi-Ruleset": "v1", "X-Normapi-Ignored-Fields": "a, b"}
            )
        ],
        lambda c: c.generate_invoice(
            BUSINESS_INVOICE, syntax="cii", profile="france", pdf_language="fr"
        ),
    ),
    (
        "generate_invoice_pdf",
        [
            document_response(
                b"%PDF\xff",
                headers={
                    "X-Normapi-Letterhead": "none",
                    "X-Normapi-Letterhead-Skipped": "requested",
                    "X-Normapi-Customer": "t-1",
                    "X-Normapi-Customer-Used": "1",
                    "X-Normapi-Customer-Limit": "9",
                },
            )
        ],
        lambda c: c.generate_invoice_pdf(BUSINESS_INVOICE, letterhead="none", pdf_language="en"),
    ),
    ("list_customers", [json_response(PAGE)], lambda c: c.list_customers(month="2026-10", limit=5)),
    (
        "customers",
        [json_response({**PAGE, "nextCursor": "b"}), json_response(PAGE)],
        lambda c: list(c.customers(limit=1)),
    ),
    (
        "get_customer",
        [
            json_response(
                {
                    "customer": "t",
                    "generated": 0,
                    "refused": 0,
                    "calls": {},
                    "monthlyInvoices": None,
                }
            )
        ],
        lambda c: c.get_customer("t:1", month="2026-09"),
    ),
    (
        "set_customer_allowance",
        [json_response({"customer": "t", "monthlyInvoices": 5})],
        lambda c: c.set_customer_allowance("t", 5),
    ),
    (
        "clear_customer_allowance",
        [lambda: httpx.Response(204)],
        lambda c: c.clear_customer_allowance("t"),
    ),
    (
        "a refusal",
        [json_response({"detail": "d", "findings": [], "rulesetVersion": "v"}, 422)],
        lambda c: c.generate_invoice(BUSINESS_INVOICE),
    ),
    (
        "a rate limit",
        [json_response({"detail": "d"}, 429, {"Retry-After": "7"})],
        lambda c: c.validate("<I/>"),
    ),
    ("a shape it refuses", [json_response({"acceptable": "yes"})], lambda c: c.validate("<I/>")),
]


def outcome(call: Callable[[Any], Any], responders: List[Responder], mode: str) -> Dict[str, Any]:
    network = Network(*responders)
    result: Any
    error: Any = None
    if mode == "sync":
        client = NormAPI(
            http_client=httpx.Client(transport=network.transport),
            api_key="nk",
            language="de",
            customer="tenant-42",
        )
        try:
            result = call(client)
        except NormapiError as caught:
            result, error = None, caught
    else:
        client_async = AsyncNormAPI(
            http_client=httpx.AsyncClient(transport=network.transport),
            api_key="nk",
            language="de",
            customer="tenant-42",
        )

        class View:
            def __getattr__(self, name: str) -> Any:
                member = getattr(client_async, name)
                if name == "customers":
                    return lambda **kw: _drain(member(**kw))
                return lambda *a, **kw: asyncio.run(member(*a, **kw))

        try:
            result = call(View())
        except NormapiError as caught:
            result, error = None, caught
    return {
        "requests": [
            (r.method, str(r.url), sorted(r.headers.multi_items()), r.content)
            for r in network.requests
        ],
        "result": result,
        "error": None
        if error is None
        else (type(error), str(error), error.status, error.detail, sorted(vars(error))),
    }


def _drain(iterator: Any) -> Any:
    async def run() -> List[Any]:
        return [row async for row in iterator]

    return iter(asyncio.run(run()))


@pytest.mark.parametrize(("name", "responders", "call"), CASES, ids=[case[0] for case in CASES])
def test_both_clients_send_the_same_requests_and_return_the_same_results(
    name: str, responders: List[Responder], call: Callable[[Any], Any]
) -> None:
    sync = outcome(call, responders, "sync")
    asynchronous = outcome(call, responders, "async")

    assert sync["requests"] == asynchronous["requests"], name
    assert sync["result"] == asynchronous["result"], name
    assert sync["error"] == asynchronous["error"], name
    assert sync["requests"], name


def public_methods(cls: type) -> Dict[str, Any]:
    return {
        name: member
        for name, member in inspect.getmembers(cls)
        if not name.startswith("_") and callable(member)
    }


def test_both_have_the_same_public_methods() -> None:
    sync = set(public_methods(NormAPI)) - {"close"}
    asynchronous = set(public_methods(AsyncNormAPI)) - {"aclose"}

    assert sync == asynchronous
    assert sync == {
        "explain_rule",
        "validate",
        "validate_report",
        "parse",
        "generate_invoice",
        "generate_invoice_pdf",
        "list_customers",
        "customers",
        "get_customer",
        "set_customer_allowance",
        "clear_customer_allowance",
    }


@pytest.mark.parametrize("name", sorted(set(public_methods(NormAPI)) - {"close"}))
def test_each_method_has_the_same_signature_and_docstring_in_both(name: str) -> None:
    sync = getattr(NormAPI, name)
    asynchronous = getattr(AsyncNormAPI, name)

    sync_parameters = inspect.signature(sync).parameters
    async_parameters = inspect.signature(asynchronous).parameters
    assert list(sync_parameters) == list(async_parameters)
    for key, parameter in sync_parameters.items():
        other = async_parameters[key]
        assert (parameter.kind, parameter.default) == (other.kind, other.default), key
    assert inspect.getdoc(sync) == inspect.getdoc(asynchronous)


def test_the_async_methods_are_coroutines_and_customers_is_an_async_generator() -> None:
    for name in public_methods(AsyncNormAPI):
        if name in ("customers", "aclose"):
            continue
        assert inspect.iscoroutinefunction(getattr(AsyncNormAPI, name)), name
    assert inspect.isasyncgenfunction(AsyncNormAPI.customers)
    assert inspect.isgeneratorfunction(NormAPI.customers)
    for name in public_methods(NormAPI):
        assert not inspect.iscoroutinefunction(getattr(NormAPI, name)), name


def test_the_constructors_take_the_same_options() -> None:
    sync = inspect.signature(NormAPI.__init__).parameters
    asynchronous = inspect.signature(AsyncNormAPI.__init__).parameters

    assert list(sync) == list(asynchronous)
    assert list(sync) == [
        "self",
        "api_key",
        "base_url",
        "language",
        "customer",
        "timeout",
        "http_client",
    ]
    assert all(sync[name].kind is inspect.Parameter.KEYWORD_ONLY for name in list(sync)[1:]), (
        "every option is keyword-only"
    )
