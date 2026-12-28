# normapi

Validate, generate and read German e-invoices — **XRechnung** (UBL and CII)
and **ZUGFeRD / Factur-X** hybrid PDFs — against the official KoSIT rule set,
without running a Java toolchain yourself.

This is the Python client for [NormAPI](https://normapi.com/en/docs). The service
embeds the official validator and the current XRechnung rule set; this package is
a thin wrapper around [httpx](https://www.python-httpx.org/), its only
dependency. It does what the TypeScript client
([`@normapi/client`](https://www.npmjs.com/package/@normapi/client)) does, at
the same version: the same methods, options and errors, under Python names.

```bash
pip install normapi
```

Python 3.9 or newer. The package is typed (`py.typed`), and `mypy --strict`
passes on it.

## Validate an invoice

```python
from pathlib import Path

from normapi import NormAPI

client = NormAPI(language="de")  # explanations in German, or "fr" for French; English when omitted
result = client.validate(Path("invoice.xml").read_bytes(), document_name="invoice.xml")

if result["acceptable"]:
    print(f"valid — checked as {result['scenario']}, rules {result['rulesetVersion']}")
else:
    for finding in result["findings"]:
        print(f"{finding['severity']} {finding['code']}: {finding['text']}")
        explanation = finding["explanation"]
        if explanation is not None:
            print(f"  {explanation.get('problem', explanation['meaning'])}")
            print(f"  fix: {explanation['fix']}")
```

A client keeps its connections open between calls: make one and reuse it, and
close it when you are done — `client.close()`, or `with NormAPI() as client:`.

Results and request data are plain `dict`s with the keys the JSON has —
`rulesetVersion`, `wellFormed`, `vatId` — typed as `TypedDict`s, so an editor
and `mypy` know every field and nothing is renamed on the way. The client, its
methods and their options use Python names (`document_name`, `api_key`,
`pdf_language`).

ZUGFeRD / Factur-X PDFs work the same way — pass the PDF bytes. The service
detects the content, extracts the embedded invoice XML, and validates that:

```python
result = client.validate(Path("rechnung.pdf").read_bytes())
```

For a single call there are functions that make and close a client themselves:

```python
import normapi

result = normapi.validate(Path("invoice.xml").read_bytes(), language="de")
```

Add `pdf="check"` to have the PDF itself examined as well (PDF/A-3 and its XMP
metadata); what it breaks comes back as warnings.

### A report for whoever issued the invoice: `validate_report`

Only the sender can correct an invoice. `validate_report` runs the same check
and returns a PDF to send them: which invoice it is, what is wrong and what a
correct invoice says, in plain words, then a part for their software with the
fix, the official rule text and the location of each point.

```python
report = client.validate_report(
    Path("invoice.xml").read_bytes(),
    document_name="invoice.xml",  # printed in the report
    language="en",  # or "de", "fr": the language of whoever reads it
)

if report["acceptable"] is False:
    Path("check-report.pdf").write_bytes(report["pdf"])
```

`acceptable` is `None` when no rules judged the document. The report is free
and never counted, takes `rules`, `pdf` and `customer` like `validate`, and is
made in memory and not stored. It holds the invoice's number, names and amounts,
so treat it like the invoice itself.

### French invoices: `rules="france"`

The German rules judge a document unless you choose otherwise. `rules="france"`
judges it by the French rules instead — FNFE's, the EN 16931 or profile rules
and then `BR-FR`:

```python
result = client.validate(Path("facture.xml").read_bytes(), rules="france")

print(result["rules"])  # 'france'
print(result["notChecked"])  # what the French rules could not check
```

The French rules are chosen, never guessed from the document: a German invoice
fails them at once. `"france"` and `"peppol"` are the values (see
[Peppol BIS](#peppol-bis-rulespeppol-and-profilepeppol)); the service refuses
any other with a 400, and the rules the document declares apply when `rules` is
left out. Explanations come in French with `language="fr"`.

A Factur-X PDF is checked as a file as well, for the profiles France checks —
PDF/A-3 and the conformance level in its XMP metadata. Those findings are
errors, and they count towards `acceptable`: `origin: "PDFA"` for the PDF/A
check, `"NORMAPI"` for a note NormAPI writes itself, such as an XMP level that
disagrees with the XML.

## Generate an invoice

Send invoice data, get back a validated XRechnung 3.0.2 (UBL). The server
computes every total in decimal arithmetic, and **no invoice leaves
unvalidated**: a returned result carries XML the official rule set accepted.

```python
import os
from pathlib import Path

from normapi import InvoiceNotPermittedError, NormAPI

client = NormAPI(api_key=os.environ["NORMAPI_API_KEY"])

try:
    generated = client.generate_invoice(
        {
            "invoiceNumber": "RE-2026-0815",
            "issueDate": "2026-08-13",
            "dueDate": "2026-09-12",
            "currency": "EUR",
            "buyerReference": "04011000-12345-03",
            "seller": {
                "name": "Muster Software GmbH",
                "vatId": "DE123456789",
                "address": {
                    "street": "Beispielstraße 12",
                    "city": "Berlin",
                    "postcode": "10115",
                    "country": "DE",
                },
                "contact": {
                    "name": "Maria Muster",
                    "phone": "+49 30 1234567",
                    "email": "maria@muster-software.de",
                },
            },
            "buyer": {
                "name": "Beispiel Handel AG",
                "address": {"city": "Hamburg", "postcode": "20095", "country": "DE"},
            },
            "payment": {"meansCode": "58", "iban": "DE02120300000000202051"},
            "lines": [
                {
                    "name": "Softwarelizenz",
                    "quantity": 3,
                    "unit": "C62",
                    "unitPrice": "199.00",
                    "vatCategory": "S",
                    "vatRate": 19,
                }
            ],
        }
    )
    Path("rechnung.xml").write_text(generated["xml"], encoding="utf-8")
    print(f"generated — {generated['scenario']}, rules {generated['rulesetVersion']}")
except InvoiceNotPermittedError as error:
    # the data describes an invoice German rules do not permit —
    # each finding names the violated rule (BR-DE-16, …) and the fields
    # of your data it concerns (seller.vatId, seller.taxNumber)
    for finding in error.findings:
        print(f"{finding['code']} [{', '.join(finding['fields'])}]: {finding['text']}")
    print("to correct:", error.fields)  # the errors' fields, each once
```

Money fields accept strings (`"199.00"`) as well as numbers — strings never
touch a float on their way to the server's BigDecimal. A `decimal.Decimal` is
sent as the text of its value, so it never touches a float either.

A refusal's `fields` are paths into the data you sent, written like the
paths of a 400: `buyer.vatId`, `lines[1].unit`, indices from 0. A missing
field is named too — a missing Leitweg-ID names `buyerReference` — and a rule
about one field of every line keeps the position open:
`lines[].vatExemptionReason`. A finding names none where no field can be
told, such as a rule on the computed totals.

Prefer CII syntax? `client.generate_invoice(data, syntax="cii")`.

### Invoices to businesses: `profile="en16931"`

The default is XRechnung, which public-sector buyers require, and which adds
three things to the European norm: a buyer reference (the Leitweg-ID,
BR-DE-15), a seller contact (BR-DE-2) and an electronic address on both sides.
Between businesses § 14 UStG accepts the norm alone. Pass the profile and
leave those out:

```python
client.generate_invoice(
    {
        "invoiceNumber": "SM-2026-047",
        "issueDate": "2026-10-20",
        "dueDate": "2026-11-03",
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
                "name": "Logo-Entwicklung",
                "quantity": 1,
                "unit": "C62",
                "unitPrice": "1200.00",
                "vatCategory": "S",
                "vatRate": 19,
            }
        ],
    },
    profile="en16931",
)
```

The document is then checked against EN 16931 itself (scenario
`EN16931 (UBL Invoice)`), and a ZUGFeRD PDF carries the profile EN 16931.

### Invoices from France: `profile="france"`

For a seller established in France, `profile="france"` writes the EN 16931
invoice with what French law adds to it, and checks it against FNFE's French
rules (`BR-FR`) before it is returned. What only France asks of an invoice goes
in the `france` object, which the profile requires: `recipient` (`"business"`,
`"abroad"`, `"consumer"` or `"public"`) and `operation` (`"goods"`,
`"services"` or `"mixed"`).

```python
client.generate_invoice(
    {
        "invoiceNumber": "F2026-0002",
        "issueDate": "2026-11-03",
        "dueDate": "2026-12-03",
        "invoicePeriod": {"startDate": "2026-10-01", "endDate": "2026-10-31"},
        "currency": "EUR",
        "seller": {
            "name": "Atelier Exemple SAS",
            "vatId": "FR88100000009",
            "registrationId": "100000009",  # the SIREN
            "registrationIdScheme": "0002",
            "electronicAddress": "facturation@atelier-riviere.example",
            "address": {
                "street": "12 rue des Tanneurs",
                "city": "Lyon",
                "postcode": "69002",
                "country": "FR",
            },
        },
        "buyer": {
            "name": "Maison Exemple SARL",
            "vatId": "FR37200000008",
            "registrationId": "200000008",
            "registrationIdScheme": "0002",
            "address": {
                "street": "55 avenue de la République",
                "city": "Nantes",
                "postcode": "44000",
                "country": "FR",
            },
        },
        "payment": {"meansCode": "58", "iban": "FR2012542547256985425874698"},
        "lines": [
            {
                "name": "Conseil en aménagement d’atelier",
                "quantity": 18,
                "unit": "HUR",
                "unitPrice": "85.00",
                "vatCategory": "S",
                "vatRate": 20,
            }
        ],
        "france": {"recipient": "business", "operation": "services"},
    },
    profile="france",
    syntax="cii",
)
```

`france` also takes `stage`, `vatOnDebits`, `vatFranchise`, the notes
`discountTerms`, `latePenalty` and `recoveryFee`, a public buyer's
`serviceCode`, a `singleTaxablePerson` and a `billingAddress`: see
`FranceInput`. A party's identifier carries its scheme in `identifierScheme`
(`"0009"` for a SIRET), and an invoice in another currency whose VAT is stated
in euros gives `taxCurrency` and `vatTotalInTaxCurrency` — these two and the
scheme belong to every profile. A mistake in the request that the French rules
would refuse is a 400 whose `detail` names the field.

In a ZUGFeRD PDF the profile is EN 16931 and the page is in French;
`pdf_language="de"` gives it in German, `pdf_language="en"` in English, and
`pdf_language="fr"` in French under any profile. The French legal mentions stay
French on every page. The option is sent only when you give it. For
`syntax="ubl"` and `"cii"` there is no page: the service ignores it and names it
in `ignoredFields`.

```python
generated = client.generate_invoice_pdf(invoice_data, profile="france", pdf_language="fr")
```

NormAPI writes and checks the invoice and hands it back to you; what you do
with it afterwards is yours.

### Peppol BIS: `rules="peppol"` and `profile="peppol"`

A Peppol BIS Billing 3.0 document — its BT-24 names Peppol — is judged by
OpenPeppol's rules without asking: `result["rules"]` is `"peppol"`. Asking for
`rules="peppol"` on any other document returns a note saying so, not a verdict.
Explain a code of a Peppol verdict with `client.explain_rule(code, rules="peppol")`:
the codes the Peppol rules share with KoSIT's read differently there.

Until 22 February 2027, when Peppol BIS Billing 3.1.0 becomes mandatory, a
Peppol result also says what that release would answer, without changing the
verdict:

```python
result = client.validate(Path("invoice-peppol.xml").read_bytes())

next_release = result.get("nextRelease")
if next_release is not None and not next_release["acceptable"]:
    # fix these before next_release["mandatoryFrom"]
    print([finding["code"] for finding in next_release["findings"]])
```

`profile="peppol"` writes Peppol BIS Billing 3.0 as UBL, checked against
OpenPeppol's rules before it is returned. Both electronic addresses need a
scheme from Peppol's list (EAS), such as `0088` for a GLN or `9930` for a German
VAT number: there is no `EM` default. `syntax="cii"`, a PDF, a letterhead,
`pdf_language`, an electronic address without a scheme from that list, and more
than one document note unless seller and buyer are both in Germany are each a
400 naming the field; what else OpenPeppol's rules refuse is a 422 naming the
rule, as under every profile.

```python
generated = client.generate_invoice(
    {
        "invoiceNumber": "P2026-0001",
        "issueDate": "2026-12-18",
        "dueDate": "2027-01-17",
        "currency": "EUR",
        "buyerReference": "PO-4711",
        "seller": {
            "name": "Muster Software GmbH",
            "vatId": "DE123456789",
            "electronicAddress": "4000001000005",
            "electronicAddressScheme": "0088",
            "address": {
                "street": "Hauptstraße 1",
                "city": "Freiburg",
                "postcode": "79098",
                "country": "DE",
            },
        },
        "buyer": {
            "name": "Beispiel Handel GmbH",
            "vatId": "ATU12345678",
            "electronicAddress": "ATU12345678",
            "electronicAddressScheme": "9914",  # an Austrian VAT number
            "address": {"street": "Ring 5", "city": "Wien", "postcode": "1010", "country": "AT"},
        },
        "payment": {"meansCode": "58", "iban": "DE02120300000000202051"},
        "lines": [
            {
                "name": "Software licence, 12 months",
                "quantity": 1,
                "unit": "ANN",
                "unitPrice": "1200.00",
                "vatCategory": "AE",
                "vatRate": 0,
                "vatExemptionReason": "Reverse charge",
            }
        ],
    },
    profile="peppol",
)

print(generated["nextRelease"])  # what Peppol BIS 3.1.0 says, or None
```

`generated["nextRelease"]` carries the release, its date, its verdict and the
codes of what it adds (`findingCodes`). A parse result names the profile
`"peppol"` for a Peppol BIS document.

### Attachments: a timesheet inside the invoice

Supporting documents (BG-24) travel inside the e-invoice as base64, or as a
link. PDF, PNG, JPEG, CSV, XLSX and ODS are permitted, up to 20 files and
3 MB together:

```python
import base64
from pathlib import Path

timesheet = Path("stundennachweis-2026-09.pdf").read_bytes()

client.generate_invoice(
    {
        **invoice_data,
        "attachments": [
            {
                "id": "SN-2026-09",
                "description": "Stundennachweis September 2026",
                "filename": "stundennachweis-2026-09.pdf",
                "mimeCode": "application/pdf",
                "content": base64.b64encode(timesheet).decode("ascii"),
            },
            {
                "id": "Leistungsbeschreibung",
                "url": "https://www.example.com/leistungsbeschreibung.pdf",
            },
        ],
    }
)
```

A type the rules do not permit, or a filename used twice, is an
`InvoiceNotPermittedError` naming BR-CL-24 or BR-DE-22. In a ZUGFeRD PDF the
files sit in the embedded XML, and the invoice page lists them.

### A payee, a tax representative, coded notes and further references

The client types the rest of what EN 16931 carries, under every profile — all
of it optional:

```python
client.generate_invoice(
    {
        **invoice_data,
        "salesOrderReference": "AB-4711",  # BT-14, your order confirmation
        "tenderReference": "LOS-3",  # BT-17
        "invoicedObject": "ZAEHLER-0815",  # BT-18, with its scheme in invoicedObjectScheme
        "invoicedObjectScheme": "AAA",
        "buyerAccountingReference": "KST-4711",  # BT-19, the buyer's cost centre
        "notes": [{"text": "Es gelten unsere AGB.", "subjectCode": "REG"}],
        "payee": {
            "name": "Beispiel Factoring GmbH",
            "identifier": "4000001000012",
            "identifierScheme": "0088",
        },
        "taxRepresentative": {
            "name": "Steuervertretung Muster GmbH",
            "vatId": "DE987654321",
            "address": {"city": "Köln", "postcode": "50667", "country": "DE"},
        },
        "payment": {
            "meansCode": "58",
            "iban": "DE02120300000000202051",
            "additionalAccounts": [{"iban": "DE17100500000123456789", "bic": "BELADEBEXXX"}],
        },
    }
)
```

- `note` stays the first note, without a subject code; `notes` holds the ones
  after it, each with a UNTDID 4451 `subjectCode` if it has one.
- The seller takes further identifiers in `additionalIdentifiers`; an address
  takes `line2`, `line3` and `countrySubdivision`.
- A line takes `attributes` (name and value), `originCountry`,
  `classifications` (code, scheme, version) and `netAmount`, the line net as
  your own program rounded it — summed into the totals in place of the
  computed one.
- `vatBreakdown` states the VAT you charged per category and rate, in place of
  the computed amount; it is refused with a 400 naming the field when it is 1.00
  or more away from the computed amount, or names a group without lines. See
  `StatedVatInput`.
- An address requires only its `country`, and `payment` may be left out — the
  European norm asks no more. XRechnung asks for city and postcode on seller,
  buyer and a delivery address, and for the payment (BR-DE-1): left out there,
  the invoice is an `InvoiceNotPermittedError` naming the rule. With
  `profile="en16931"` an invoice that is already settled can go without
  `payment`.

## Generate a ZUGFeRD hybrid PDF

The complete hybrid: a human-readable A4 invoice page as PDF/A-3 with the
validated CII invoice embedded — ready to email to any recipient, with or
without e-invoicing software.

```python
generated = client.generate_invoice_pdf(invoice_data)
Path("rechnung.pdf").write_bytes(generated["pdf"])
print(generated["scenario"])
```

The embedded invoice is an XRechnung; `profile="en16931"` makes the PDF a
ZUGFeRD EN 16931 hybrid for a business recipient, and `profile="france"`
one for a seller in France, with its page in French.

### The page's language: `pdf_language`

The page is German, and French under `profile="france"`. `pdf_language="en"`
prints it in English: the labels, dates as `08 Dec 2026` and amounts as
`1,234.56`. `"de"` and `"fr"` choose the other two. The embedded XML is the
same in every language.

```python
generated = client.generate_invoice_pdf(invoice_data, profile="en16931", pdf_language="en")
```

### Your letterhead: `letterhead="none"`

The invoice page is printed on your account's letterhead when it has one,
uploaded in the dashboard at <https://normapi.com/konto/briefkopf>. There is
nothing to pass for that: `letterhead` defaults to `"auto"`, and `"none"` gives
the standard layout.

```python
generated = client.generate_invoice_pdf(invoice_data, letterhead="none")
# generated["letterhead"]: the id of the letterhead the PDF is printed on, else None
# generated["letterheadSkipped"]: why the account's letterhead was left out, else None —
# here "requested", if the account has a letterhead
```

`auto` prints it on the letterhead unless the call is for one of your
customers (`customer`), the letterhead names a seller and the invoice's seller
is another, or the letterhead waits for confirmation in the dashboard or
failed its re-check. `letterheadSkipped` then says why: `customer-call`,
`seller-mismatch`, `needs-confirmation` or `recheck-failed`, and `requested`
for `"none"`; a reason a later service adds comes through as it was sent. An
account without a letterhead gets `None` for both. A letterhead is never named
by its id, and the client has no methods for managing one; that is done in the
dashboard.

## Read an incoming invoice

`parse` turns a received e-invoice into data — XRechnung or any EN 16931
invoice as UBL or CII, or a ZUGFeRD / Factur-X PDF, whose embedded XML is what
gets read. Free and never counted, like validation; no key needed.

```python
parsed = client.parse(Path("eingang.pdf").read_bytes())
invoice, stated = parsed["invoice"], parsed["stated"]

seller, payment = invoice["seller"], invoice["payment"]
print(
    invoice["invoiceNumber"],
    seller["name"] if seller else None,
    payment["iban"] if payment else None,
)
for line, line_stated in zip(invoice["lines"], stated["lines"]):
    print(line["name"], line["quantity"], line["unit"], line_stated["netAmount"])
print(f"due: {stated['amountDue']} {invoice['currency']}")
```

- `invoice` has the shape `generate_invoice` takes, so a document can be read,
  changed and generated again — `generate_invoice(invoice, profile=parsed["profile"])`
  with the `profile` the result names: `"xrechnung"`, `"en16931"`, `"france"` for an
  invoice read as French, `"peppol"` for a Peppol BIS document, or `None` for any
  other declaration, and for a
  profile this version does not know, so that a profile the service names later
  does not cost you the result. Every field is present, `None` where the
  document has no value — except `france` (what a French invoice carries, with
  `recipient`, `operation` and the rest), `taxCurrency`, `vatTotalInTaxCurrency`,
  a party's `identifierScheme`, and the terms of the payee section above (`notes`, the four
  references, `payee`, `taxRepresentative`, `additionalIdentifiers`, the address
  lines, `additionalAccounts`, and a line's `attributes`, `originCountry` and
  `classifications`), which are absent or `None` where the document has none.
  These are read leniently, since a later service may add to them: every part
  of `france` is optional and may be `None`, a value of `recipient`,
  `operation` or `stage` this version does not know comes through as the text
  it was, a part it does not know stays as it came, and a part of the wrong
  type is read as absent. None of that costs you the result. A line's
  `netAmount` stays out: the stated net is in `stated`, below.
- `stated` holds what generation computes and the invoice shape therefore
  leaves out — the totals, the VAT breakdown, each line's net — as exact
  decimal strings, never a float: `"336.9"` stays `"336.9"`.
- `notMapped` lists every value of the document the result does not carry,
  each path with a count: a line's accounting reference (BT-133), a buyer's
  legal form, a date that is no date. Empty for an invoice NormAPI generated;
  nothing is dropped without a trace.
- `validate=True` adds the KoSIT verdict as `validation`, exactly what
  `validate` returns. Without it no rules run, and `validation` is `None`.

A document with gaps is read as far as it goes. Only one that is no invoice at
all raises: a `NormapiError` with `status` 422 and a `detail` that says why —
not well-formed XML, a DOCTYPE, a root that is no invoice, a PDF without one.

## Invoicing for your own customers

Software that generates invoices for its own customers — accounting, a shop
system, a portal — names the customer each call is for. It stays one account
with one allowance; NormAPI counts each customer on its own, and you can hold
any customer to a monthly ceiling.

```python
import os

from normapi import CustomerQuotaExceededError, NormAPI

# One client per customer, or `customer=` on a single call (None for none).
client = NormAPI(api_key=os.environ["NORMAPI_KEY"], customer="tenant-42")

try:
    generated = client.generate_invoice(invoice)
    # generated["customerQuota"]: {"used": ..., "limit": ...} when tenant-42 has a ceiling, else None
except CustomerQuotaExceededError as error:
    # tenant-42 generated its error.limit invoices this month; the others carry on
    print(error.customer, error.used, error.limit, error.resets_at)

client.set_customer_allowance("tenant-42", 500)  # at most 500 invoices a month
client.clear_customer_allowance("tenant-42")

# The month, to bill each customer on what it generated:
for row in client.customers(month="2026-10"):
    print(row["customer"], row["generated"], row["refused"], row["monthlyInvoices"])
```

- The reference is `X-Normapi-Customer`: 1–64 letters, digits and `. _ : -`,
  starting with a letter or digit, case-sensitive. Send your internal id,
  never a name or an email address — it is stored in the usage counters and
  the request log.
- It is sent with `validate`, `parse`, `generate_invoice` and
  `generate_invoice_pdf`, and counts only on calls with a key.
- `CustomerQuotaExceededError` is a 429 but not a `RateLimitError`: its
  `retry_after_seconds` runs to the start of the next month (`resets_at`).
- `list_customers(month=, limit=, cursor=)` reads one page; `customers()`
  walks them all; `get_customer(ref)` reads one. These need a key that belongs
  to an account. A key bound to one customer in the account area counts for
  that customer without the header, sees only that customer, and cannot change
  a ceiling.

## Reading the result

- **`acceptable` is the verdict.** Base accept/reject decisions on this flag
  and nothing else.
- `schematronValid` is *not* a verdict: the German rule set emits
  informational advisories on perfectly valid invoices, and any advisory sets
  it false while `acceptable` stays true.
- `businessRulesEvaluated: False` means a schema failure stopped the pipeline
  early — an empty findings list then means "not checked", never "nothing
  wrong".
- `scenario` names the rules that judged the document: an XRechnung invoice
  gets the German CIUS (`EN16931 XRechnung (UBL Invoice)`), a plain EN 16931
  profile — typical for B2B ZUGFeRD — gets the European core rules
  (`EN16931 (CII)`). `scenario: None` means no rule scenario matched the
  declared profile: nothing was checked, and `acceptable: False` is a refusal
  to judge, not a judgement.
- Every result records `rulesetVersion`, so a verdict can always be traced to
  the rules in force when it was made.
- A generated invoice's `ignoredFields` lists what the data carried that no
  part of an invoice knows — `lines[0].articleNumber` sent for
  `sellerItemId` — and so went into no document. Empty when every field was
  used.
- `text` is the rule set's own wording. `explanation` says the same in plain
  language — `meaning`, `cause`, `fix`, and a `url` to where the rule is
  explained — in German, English or French
  (`language="de"`, `"en"` or `"fr"`, English by default). Every finding is
  explained, those of the XML schema and of the PDF check included. For a reader
  who has never seen a rule code it also has `problem`, what is wrong in one
  sentence, and `correction`, what a correct invoice says.
- `inThisInvoice` is what this very invoice says: "This invoice says EUR 999.99;
  by calculation it is EUR 336.90." It is left out where the service cannot name
  it for certain. It quotes the invoice, so keep it out of your logs.
- `rules` is `"france"` when the French rules judged the document, `"peppol"`
  when OpenPeppol's did, and is left out of every other result. That includes
  an EXTENDED-CTC-FR invoice you did not ask `rules="france"` for: its
  identifier is one only France uses, so the service judges it by the French
  rules anyway (its PDF, if it is one, is then not checked). A Peppol BIS
  Billing 3.0 document is judged by the Peppol rules unasked in the same way.
- `suggestedRules` is `"france"` when the document looks like a French invoice
  and was checked without the French rules. The verdict is the German rules';
  validate again with `rules="france"` to have France's judge it. Left out
  otherwise.
- `"france"` and `"peppol"` are the rule sets today, in `rules` and in
  `suggestedRules`. Both are typed `RuleSet`, `"france"`, `"peppol"` or any
  other text, so a rule set the service names later reaches you as its name
  rather than costing you the result: the client passes on any other non-empty
  value the service sends. (The option `rules` you send is `"france"` or
  `"peppol"`.)
- `notChecked` lists what a verdict does not cover, as fixed words. Under the
  French rules, what they could not check from the invoice alone:
  `siren-status`, `ppf-directory`, `invoice-number-uniqueness`,
  `rules-outside-schematron`, and `chorus-pro` for a public buyer. Under the
  Peppol rules: `participant-registration`, `peppol-envelope` and
  `receiver-rules`. A Peppol document the Peppol rules do not check — a
  Self-Billing document, an SBDH envelope, a Peppol invoice inside a PDF — is
  judged by the German rules with one word saying why: `peppol-self-billing`,
  `peppol-envelope-upload` or `peppol-in-pdf`. It is left out when empty. The
  words are typed as plain strings: a word added later reaches you instead of
  costing you the result.
- `nextRelease`, on a Peppol result until 22 February 2027, is what Peppol BIS
  Billing 3.1.0 would answer: its `rulesetVersion`, `mandatoryFrom`,
  `acceptable`, and the `findings` it adds. It never changes the verdict, and a
  `nextRelease` this version cannot read is left out rather than costing you
  the result.
- `origin` says what produced a finding: `SCHEMA` and `SCHEMATRON` for every
  invoice, `PDFA` (the PDF/A-3 check of a Factur-X PDF) in the results of the
  French rules, and `NORMAPI` (a note from NormAPI itself, such as a profile
  France does not accept, or a document the Peppol rules do not check) in the
  results of the French and the Peppol rules. `validate()` raises on a finding
  of any other origin rather than return a result with a finding missing.
- `test` is the assertion that failed, and is `None` for schema findings and
  for every finding of the Peppol rules: OpenPeppol's rule files run on
  NormAPI's server only.
- `rule` is the rule a finding belongs to, and it is present only in the
  results of the French rules. FNFE's French rules write one assert per rule and
  field, so the `code` `BR-FR-05_BT-22-1` belongs to the `rule` `BR-FR-05`, the
  code that carries the explanation. Everywhere else the rule is the `code` and
  `rule` is left out.

### Explain a code you already have

A code from a log, or from another validator's report, gets the same
explanation a finding carries:

```python
rule = NormAPI(language="de").explain_rule("br-de-15")
# {"code": "BR-DE-15", "language": "de", "explanation": {"meaning": ..., "cause": ..., "fix": ..., "url": ...,
#                 "problem": ..., "correction": ...}}
```

Case does not matter; the result spells the code as the rule set does. A French
assert id names its rule: `client.explain_rule("BR-FR-05_BT-21")` answers with
`code: "BR-FR-05"`, explained in French when the client was made with
`language="fr"`. It returns `None` for a code no rule has. The codes of the XML
schema (`cvc-*`) are no rules: only a finding carries their explanation.

## Errors

An **invalid invoice is not an error** — it is a successful validation with
`acceptable: False`. Errors are raised only when the request itself could not
be processed. Each error carries `status` and `detail`, the problem detail the
service sent (RFC 9457), and its own fields:

| Error | When | Fields besides `status` and `detail` |
| --- | --- | --- |
| `NormapiError` | any other 4xx/5xx, and a response of a shape the client cannot verify | `message` |
| `RateLimitError` | 429, over the per-client budget | `retry_after_seconds` |
| `CustomerQuotaExceededError` | 429 from generation, a customer reached its monthly ceiling | `customer`, `used`, `limit`, `resets_at`, `retry_after_seconds` |
| `ValidatorBusyError` | 503, every validation slot busy | `retry_after_seconds` |
| `InvoiceNotPermittedError` | 422 from generation, the rule set does not permit the invoice | `findings`, `ruleset_version`, `fields` |

All of them derive from `NormapiError`.

```python
from normapi import (
    CustomerQuotaExceededError,
    NormapiError,
    NormAPI,
    RateLimitError,
    ValidatorBusyError,
)

try:
    NormAPI().validate(xml)
except CustomerQuotaExceededError:
    # generation only: this customer reached its monthly ceiling — raise it, or wait for the month
    ...
except RateLimitError as error:
    # over the per-client budget — wait error.retry_after_seconds, then retry
    ...
except ValidatorBusyError as error:
    # every validation slot busy — retry after error.retry_after_seconds
    ...
except NormapiError as error:
    # 400 empty body, 413 too large, 415 not XML/PDF, 422 unreadable PDF …
    print(error.status, error.detail)
```

A network failure or a timeout is not wrapped: you get the `httpx` exception
(`httpx.ConnectError`, `httpx.ReadTimeout` …) as it is.

The client sends a call once. It does not retry on its own, and it sends no
`Idempotency-Key`: waiting out a `RateLimitError` or a `ValidatorBusyError` and
trying again is yours to do, with the `retry_after_seconds` the error carries.

## Async

`AsyncNormAPI` has the same methods, the same options and the same results, awaited:

```python
import asyncio

from normapi import AsyncNormAPI


async def main() -> None:
    async with AsyncNormAPI(api_key="nk_live_…") as client:
        result = await client.validate(xml)
        print(result["acceptable"])

        async for row in client.customers(month="2026-10"):
            print(row["customer"], row["generated"])


asyncio.run(main())
```

Cancelling the task cancels the request. For a deadline, pass `timeout=` to the
client or to a single call (`await client.validate(xml, timeout=10)`): the value
is the `httpx` timeout, in seconds for each phase of the call, and the client's
own default is 60 seconds.

## Your own deployment, your own `httpx` client

```python
from normapi import NormAPI

client = NormAPI(base_url="https://api.example.com")
result = client.validate(xml)
```

To use a proxy, a transport or your own connection limits, pass a client you made:
`NormAPI(http_client=httpx.Client(proxy=…))`, or an `httpx.AsyncClient` to
`AsyncNormAPI`. You close what you pass in; a client this package made is closed
by `close()` (or leaving the `with` block).

## Requirements

Python 3.9+, and `httpx` 0.25 or newer.

## Fair use

The public endpoint is rate-limited per client (HTTP 429 with `Retry-After`)
and answers 503 when all validation slots are busy. Both are momentary —
back off and retry. Uploaded invoices are validated in memory and discarded;
see the privacy policy at <https://normapi.com/en/privacy>.

## Getting an API key

Validation works without one, under anonymous rate limits — the examples above
need no account. Generating invoices does: create a free account, make a key,
and pass it as `api_key`. See <https://normapi.com/en/docs>.

## Questions

Anything about your account or invoice data goes to kontakt@normapi.de.

## License

MIT — see [LICENSE](./LICENSE).
