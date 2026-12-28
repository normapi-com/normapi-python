"""The package as published: its version, its marker, its public names, its types."""

from __future__ import annotations

import re
import typing
from pathlib import Path

import pytest

import normapi
from normapi import _types

ROOT = Path(__file__).parent.parent


def test_the_version_is_the_one_in_pyproject() -> None:
    declared = re.search(
        r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M
    )

    assert declared is not None
    assert normapi.__version__ == declared.group(1) == "0.15.0"


def test_the_pypi_page_links_the_source_repository() -> None:
    urls = (ROOT / "pyproject.toml").read_text(encoding="utf-8").split("[project.urls]")[1]

    assert 'Repository = "https://github.com/normapi-com/normapi-python"' in urls


def test_the_typed_marker_ships_with_the_package() -> None:
    assert (Path(normapi.__file__).parent / "py.typed").is_file()


def test_every_name_in_all_exists() -> None:
    for name in normapi.__all__:
        assert hasattr(normapi, name), name


def test_every_shape_is_exported() -> None:
    shapes = {
        name
        for name, member in vars(_types).items()
        if not name.startswith("_")
        and isinstance(member, type)
        and hasattr(member, "__required_keys__")
    }

    assert shapes - set(normapi.__all__) == set()


@pytest.mark.parametrize(
    "shape",
    [
        member
        for name, member in vars(_types).items()
        if isinstance(member, type) and hasattr(member, "__required_keys__")
    ],
    ids=lambda shape: shape.__name__,
)
def test_the_annotations_of_every_shape_resolve_at_runtime(shape: type) -> None:
    """``typing.get_type_hints`` works on each TypedDict, on Python 3.9 as well."""
    hints = typing.get_type_hints(shape)

    assert hints


def test_the_typed_dicts_are_the_ones_of_the_typescript_client() -> None:
    """A spot check of keys against ``src/index.ts``: required and optional as there."""
    assert _types.InvoiceInput.__required_keys__ == {
        "invoiceNumber",
        "issueDate",
        "currency",
        "seller",
        "buyer",
        "lines",
    }
    assert {
        "france",
        "taxCurrency",
        "vatTotalInTaxCurrency",
        "precedingInvoices",
        "payment",
        "salesOrderReference",
        "tenderReference",
        "invoicedObject",
        "invoicedObjectScheme",
        "buyerAccountingReference",
        "notes",
        "payee",
        "taxRepresentative",
        "vatBreakdown",
    } <= _types.InvoiceInput.__optional_keys__
    assert _types.FranceInput.__required_keys__ == {"recipient", "operation"}
    assert _types.PartyInput.__required_keys__ == {"name", "address"}
    assert "additionalIdentifiers" in _types.PartyInput.__optional_keys__
    assert _types.AddressInput.__required_keys__ == {"country"}
    assert _types.AddressInput.__optional_keys__ == {
        "street",
        "line2",
        "line3",
        "city",
        "postcode",
        "countrySubdivision",
    }
    assert "additionalAccounts" in _types.PaymentInput.__optional_keys__
    assert {"attributes", "originCountry", "classifications", "netAmount"} <= (
        _types.LineInput.__optional_keys__
    )
    assert _types.NoteInput.__required_keys__ == {"text"}
    assert _types.IdentifierInput.__required_keys__ == {"id"}
    assert _types.AccountInput.__required_keys__ == {"iban"}
    assert _types.PayeeInput.__required_keys__ == {"name"}
    assert _types.TaxRepresentativeInput.__required_keys__ == {"name", "vatId", "address"}
    assert _types.AttributeInput.__required_keys__ == {"name", "value"}
    assert _types.ClassificationInput.__required_keys__ == {"code", "scheme"}
    assert _types.StatedVatInput.__required_keys__ == {"category", "rate", "vatAmount"}
    assert _types.ParsedPayee.__required_keys__ == {"name", "identifier", "registrationId"}
    assert _types.ParsedTaxRepresentative.__required_keys__ == {"name", "vatId", "address"}
    assert _types.LineInput.__required_keys__ == {
        "name",
        "quantity",
        "unit",
        "unitPrice",
        "vatCategory",
    }
    assert _types.PaymentInput.__required_keys__ == {"meansCode"}
    assert _types.CardInput.__required_keys__ == {"number"}
    assert _types.ValidationResult.__optional_keys__ == {
        "rules",
        "suggestedRules",
        "notChecked",
        "nextRelease",
    }
    assert _types.RuleInfo.__optional_keys__ == {"rules"}
    assert _types.NextRelease.__required_keys__ == {
        "rulesetVersion",
        "mandatoryFrom",
        "acceptable",
        "findings",
    }
    assert _types.GeneratedNextRelease.__required_keys__ == {
        "rulesetVersion",
        "mandatoryFrom",
        "acceptable",
        "findingCodes",
    }
    assert "nextRelease" in _types.GeneratedInvoice.__required_keys__
    assert _types.Finding.__optional_keys__ == {"rule", "inThisInvoice"}
    assert _types.Explanation.__required_keys__ == {"meaning", "cause", "fix", "url"}
    assert _types.Explanation.__optional_keys__ == {"problem", "correction"}
    assert _types.CheckReport.__required_keys__ == {"pdf", "acceptable", "rulesetVersion"}
    assert "fields" in _types.RefusedFinding.__required_keys__
    assert _types.SingleTaxablePersonInput.__required_keys__ == {
        "memberId",
        "name",
        "vatId",
        "address",
    }
    assert _types.AllowanceChargeInput.__required_keys__ == {"vatCategory"}
    assert _types.ParsedFrance.__required_keys__ == set()
