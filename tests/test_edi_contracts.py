import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.edi.contracts import ApprovedFact, Candidate
from eval.edi_manifest import ManifestRow, validate_split

FIXTURES = Path("data/synthetic/edi")
LANTERN = "00000000-0000-0000-0000-000000000001"


def test_fixture_contract():
    def csv_ref(row, column):
        return {"document_version": LANTERN, "locator": {"kind": "csv", "row": row, "column": column}}

    expected = json.loads((FIXTURES / "expected.json").read_text())
    with (FIXTURES / "lantern.csv").open() as file:
        _, *rows = csv.reader(file)
    facts = {}
    for index, (_, year, lexeme) in enumerate(rows, 2):
        magnitude = Decimal(lexeme.strip("()").replace(".", ""))
        amount = (-magnitude if lexeme.startswith("(") else magnitude) * 1000000
        fields = {
            "raw_value": lexeme, "numeric_format": "vi", "raw_unit": "million_VND", "multiplier": 1000000, "value_vnd": amount,
            "value_evidence": csv_ref(index, 3), "period_evidence": csv_ref(index, 2), "unit_evidence": csv_ref(1, 3),
            "context": {"entity": "lantern", "metric": "revenue_net", "period": {
                "kind": "flow", "start": f"{year}-01-01", "end": f"{year}-12-31"},
                "scope": "consolidated", "regime": "VAS", "currency": "VND"},
        }
        candidate = Candidate.model_validate(fields)
        fact = ApprovedFact.model_validate(candidate.model_dump())
        facts[fact.context.period.end.isoformat()] = fact.model_dump(mode="json")
    for target in expected["lantern"]:
        result = facts[target["period_end"]]
        assert result["value_vnd"] == target["value_vnd"]
        assert result["value_evidence"]["locator"] == {"kind": "csv", "row": target["row"], "column": target["column"]}

    ir = json.loads((FIXTURES / "kite-ir.json").read_text())
    table = ir["tables"][0]
    cells = table["cells"]

    def pdf_ref(cell):
        return {"document_version": ir["document_version"], "locator": {
            "kind": "pdf", "page_index": table["page_index"], "cell_id": cell}}

    fields = {
        "raw_value": cells["assets"], "numeric_format": "decimal_point", "raw_unit": "VND", "multiplier": 1, "value_vnd": cells["assets"],
        "value_evidence": pdf_ref("assets"), "period_evidence": pdf_ref("header"), "unit_evidence": pdf_ref("caption"),
        "context": {"entity": "kite", "metric": "total_assets", "period": {
            "kind": "stock", "as_of": date.fromisoformat("-".join(reversed(cells["header"].split("/"))))},
            "scope": "separate", "regime": "VAS", "currency": "VND"},
    }
    kite = ApprovedFact.model_validate(Candidate.model_validate(fields).model_dump()).model_dump(mode="json")
    assert kite["context"]["period"]["as_of"] == expected["kite"]["as_of"]
    assert kite["value_vnd"] == expected["kite"]["value_vnd"]
    assert kite["value_evidence"]["locator"]["cell_id"] == expected["kite"]["cell_id"]
    assert kite["value_evidence"]["locator"]["page_index"] == expected["kite"]["page_index"]
    missing = dict(fields, raw_value=cells["missing"], value_vnd=None, value_evidence=pdf_ref("missing"))
    assert Candidate.model_validate(missing).value_vnd is None
    with pytest.raises(ValidationError):
        ApprovedFact.model_validate(missing)
    with pytest.raises(ValidationError):
        ApprovedFact.model_validate(dict(fields, unit_evidence=None))


@pytest.fixture
def benchmark():
    rows = [
        ManifestRow(issuer=f"Company {index}", company_id=f"company-{index}", report_family=f"report-{index}",
                    sha256=f"{index:064x}", rights_reference="synthetic-test", rights_verified=True,
                    split="development" if index < 20 else "holdout", annotation_version="v1")
        for index in range(30)
    ]
    registry = {row.company_id: [row.issuer, f"Ticker {index}"] for index, row in enumerate(rows)}
    validate_split(rows, registry)
    return rows, registry


@pytest.mark.parametrize("key", ["report_family", "sha256"])
def test_holdout_overlap(benchmark, key):
    rows, registry = benchmark
    rows[-1] = rows[-1].model_copy(update={key: getattr(rows[0], key)})
    with pytest.raises(ValueError, match=key):
        validate_split(rows, registry)


def test_holdout_rejects_company_under_different_registered_alias(benchmark):
    rows, registry = benchmark
    rows[-1] = rows[-1].model_copy(update={"issuer": "  TICKER 0 ", "company_id": rows[0].company_id})
    with pytest.raises(ValueError, match="Split overlap for company_id"):
        validate_split(rows, registry)


@pytest.mark.parametrize("issuer", ["Ticker 0", "Unregistered Company"])
def test_holdout_rejects_incorrect_company_id(benchmark, issuer):
    rows, registry = benchmark
    rows[-1] = rows[-1].model_copy(update={"issuer": issuer})
    with pytest.raises(ValueError, match="canonical company_id"):
        validate_split(rows, registry)


def test_holdout_rejects_ambiguous_registry(benchmark):
    rows, registry = benchmark
    registry[rows[-1].company_id].append(" TICKER 0 ")
    with pytest.raises(ValueError, match="ambiguous issuer alias"):
        validate_split(rows, registry)


def test_holdout_counts_companies_across_aliases(benchmark):
    rows, registry = benchmark
    for index in range(20, 30):
        company = index % 4 + 20
        rows[index] = rows[index].model_copy(update={
            "issuer": f"Ticker {company}", "company_id": f"company-{company}",
        })
    with pytest.raises(ValueError, match="at least five companies"):
        validate_split(rows, registry)


@pytest.mark.parametrize("field, value", [
    ("value_vnd", "100000000000000000000000000000000"),
    ("value_vnd", "0.0000001"),
    ("multiplier", 1000),
    ("raw_value", "—"),
    ("period_evidence", None),
])
def test_incomplete_or_invalid_snapshot_never_forms_approved_contract(field, value):
    ref = {"document_version": LANTERN, "locator": {"kind": "csv", "row": 1, "column": 1}}
    fields = {
        "context": {"entity": "lantern", "metric": "total_assets",
                    "period": {"kind": "stock", "as_of": "2024-12-31"},
                    "scope": "consolidated", "currency": "VND", "regime": "VAS"},
        "raw_value": "12", "numeric_format": "decimal_point", "raw_unit": "VND", "multiplier": 1, "value_vnd": "12",
        "value_evidence": ref, "period_evidence": ref, "unit_evidence": ref,
    }
    assert ApprovedFact.model_validate(fields).value_vnd == Decimal(12)
    fields[field] = value
    with pytest.raises(ValidationError):
        ApprovedFact.model_validate(fields)


@pytest.mark.parametrize(("raw", "number_format", "multiplier", "unit", "normalized"), [
    ("12", "decimal_point", 1, "VND", "13"),
    ("(1.234)", "vi", 1000000, "million_VND", "1234000000"),
    ("1.234,56", "vi", 1000, "thousand_VND", "1234559"),
    ("1.234", "decimal_point", 1, "VND", "1234"),
    ("12", "vi", 1000, "thousand_VND", "12"),
    ("12e3", "decimal_point", 1, "VND", "12000"),
    ("12.34", "vi", 1, "VND", "1234"),
    ("1,234", None, 1, "VND", "1234"),
])
def test_approved_snapshot_rejects_inconsistent_normalization(raw, number_format, multiplier, unit, normalized):
    fact = make_approved_snapshot()
    with pytest.raises(ValidationError):
        ApprovedFact.model_validate(fact.model_copy(update={
            "raw_value": raw, "numeric_format": number_format,
            "multiplier": multiplier, "raw_unit": unit, "value_vnd": Decimal(normalized),
        }))


def make_approved_snapshot():
    ref = {"document_version": LANTERN, "locator": {"kind": "csv", "row": 1, "column": 1}}
    return ApprovedFact.model_validate({
        "context": {"entity": "lantern", "metric": "total_assets",
                    "period": {"kind": "stock", "as_of": "2024-12-31"},
                    "scope": "consolidated", "regime": "VAS", "currency": "VND"},
        "raw_value": "1.234,56", "numeric_format": "vi",
        "raw_unit": "thousand_VND", "multiplier": 1000, "value_vnd": "1234560",
        "value_evidence": ref, "period_evidence": ref, "unit_evidence": ref,
    })


def test_approved_snapshot_preserves_large_exact_decimal():
    fact = make_approved_snapshot()
    value = "12345678901234567890123456789012.123456"
    payload = fact.model_dump() | {
        "raw_value": value, "numeric_format": "decimal_point",
        "raw_unit": "VND", "multiplier": 1, "value_vnd": value,
    }
    assert ApprovedFact.model_validate(payload).model_dump(mode="json")["value_vnd"] == value
