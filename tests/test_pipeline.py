from pathlib import Path

import pytest
from openpyxl import Workbook

from app.ingest.parse import parse
from app.ingest.validate import validate
from app.query.parse_question import parse_question
from app.query.templates import lookup


def test_parse_sample():
    report = validate(parse(Path("data/synthetic/example.csv")))
    assert report.facts[0].value_vnd == 1_250_000_000
    assert report.facts[0].source_row == 2
    assert len(report.file_hash) == 64


def test_reject_invalid_and_duplicate(tmp_path):
    path = tmp_path / "input.csv"
    path.write_text("ticker,period,scope,metric,value,unit\nABC,2025,consolidated,revenue,NaN,VND\n")
    with pytest.raises(ValueError, match="Dòng 2"):
        parse(path)
    path.write_text("ticker,period,scope,metric,value,unit\n" + "ABC,2025,consolidated,revenue,1,VND\n" * 2)
    with pytest.raises(ValueError, match="trùng"):
        validate(parse(path))


def test_xlsx_source_and_formula_rejection(tmp_path):
    path = tmp_path / "input.xlsx"
    book = Workbook()
    book.active.title = "BCTC"
    book.active.append(["ticker", "period", "scope", "metric", "value", "unit"])
    book.active.append(["ABC", 2025, "separate", "revenue", 3, "VND"])
    book.save(path)
    assert parse(path).facts[0].source_sheet == "BCTC"
    book.active["E2"] = "=1+2"
    book.save(path)
    with pytest.raises(ValueError, match="công thức"):
        parse(path)


def test_question_requires_unambiguous_scope():
    q = parse_question("Doanh thu hợp nhất của ABC năm 2025")
    assert (q.ticker, q.metric, q.period) == ("ABC", "revenue", 2025)
    with pytest.raises(ValueError):
        parse_question("Doanh thu của ABC năm 2025")
    with pytest.raises(ValueError):
        parse_question("Doanh thu hợp nhất của ABC năm 2024 và 2025")


def test_duplicate_sources_do_not_give_answer():
    class Connection:
        def transaction(self):
            from contextlib import nullcontext
            return nullcontext()

        def execute(self, sql, params=None):
            return self

        def fetchall(self):
            return [{"value_vnd": 1}, {"value_vnd": 2}]

    q = parse_question("Doanh thu hợp nhất của ABC năm 2025")
    with pytest.raises(ValueError, match="nhiều nguồn"):
        lookup(Connection(), q)


def test_question_does_not_ignore_extra_conditions():
    with pytest.raises(ValueError):
        parse_question("Doanh thu hợp nhất của ABC năm 2025 tăng bao nhiêu phần trăm?")
    with pytest.raises(ValueError):
        parse_question("Doanh thu hợp nhất của abc năm 2025")
