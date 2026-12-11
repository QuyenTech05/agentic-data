from contextlib import nullcontext
from decimal import Decimal

import pytest

from app.ingest.review import approve
from eval.run_eval import evaluate, synthetic_cases


def test_eval_reports_failures_and_has_100_synthetic_cases():
    cases = list(synthetic_cases())
    assert len(cases) == 100
    cases[0]["expected"]["ticker"] = "WRONG"
    result = evaluate(cases)
    assert result["correct"] == 99
    assert result["failures"][0]["actual"]["ticker"] == "ABC"


def test_review_records_old_and_corrected_values():
    class Connection:
        def __init__(self):
            self.calls = []

        def transaction(self):
            return nullcontext()

        def execute(self, sql, params):
            self.calls.append((sql, params))
            return self

        def fetchone(self):
            return {"id": 2, "value_vnd": Decimal(100)}

    conn = Connection()
    result = approve(conn, 2, "Lan", "120.5")
    assert result["new_value_vnd"] == Decimal("120.5")
    assert conn.calls[-1][1] == (2, "Lan", Decimal(100), Decimal("120.5"))
    with pytest.raises(ValueError):
        approve(conn, 2, "Lan", "NaN")
