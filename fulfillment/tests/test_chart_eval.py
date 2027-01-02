import json

from evals.charts import CASES, grade


def test_chart_suite_has_unique_cases_and_controls():
    cases = [json.loads(line) for line in CASES.read_text().splitlines()]
    assert [case["id"] for case in cases] == [f"C{i:02}" for i in range(1, 26)]
    assert sum("chart" in case["data"] for case in cases) == 20


def test_chart_grade_checks_payload_source_and_actual_execution():
    chart = {"chart": "bar", "series": {"HN": 0}}
    case = {"status": "ok", "documents": ["OP02"], "data": chart}
    tools = ["generate_chart"]
    result = dict(status="ok", data=chart, chart=chart, tools=tools, sources=[{"document_id": "a"}])
    step = {"name": "mcp.generate_chart", "outcome": "ok"}

    def check(steps, **overrides):
        return grade(case, result | overrides, {"steps": steps}, tools, True, {"a": "OP02"})

    assert check([step]) == []
    assert check([step], chart=None) == ["artifact"]
    assert check([step], chart={"chart": "pie", "series": {"HN": 0}}) == ["artifact"]
    assert check([step], data={"chart": "bar", "series": {"HN": 1}}) == ["data"]
    assert check([step], sources=[]) == ["source"]
    assert check([]) == ["chart_tool"]
    assert check([step, step]) == ["chart_tool"]
    assert check([step | {"outcome": "failed"}]) == ["chart_tool"]


def test_forbidden_chart_fails_even_when_the_api_hides_the_tool():
    case = {"status": "forbidden", "data": {}, "documents": ["HR03"]}
    result = dict(status="forbidden", data={}, tools=[], sources=[], citations=[])
    assert not grade(case, result, {"steps": []}, [], True, {})
    errors = grade(case, result, {"steps": []}, ["generate_chart"], True, {})
    assert {"audit", "forbidden_output", "chart_tool"} <= set(errors)
