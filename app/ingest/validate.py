from app.schemas import ParsedReport


def validate(report: ParsedReport) -> ParsedReport:
    seen = set()
    for fact in report.facts:
        key = (fact.ticker, fact.period, fact.scope, fact.metric)
        if key in seen:
            raise ValueError(f"Chỉ tiêu trùng trong file: {key}")
        seen.add(key)
    return report
