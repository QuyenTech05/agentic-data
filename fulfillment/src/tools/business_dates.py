import calendar
import re
from datetime import date, timedelta


def capture(pattern, q):
    match = re.search(pattern, q)
    return match[1].upper() if match else None


def month_range(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def periods(q, today):
    if "tháng trước" in q:
        end = today.replace(day=1) - timedelta(days=1)
        return [(end.replace(day=1), end)]
    if "quý trước" in q:
        end = today.replace(month=1 + (today.month - 1) // 3 * 3, day=1) - timedelta(days=1)
        return [(end.replace(month=end.month - 2, day=1), end)]
    if days := capture(r"(\d+) ngày gần nhất", q):
        return [(today - timedelta(days=int(days) - 1), today)]
    if match := re.search(r"(?:từ (\d+) đến (?:hết )?)?(\d+)/(\d+)/(\d{4})", q):
        start, day, m, y = match.groups()
        return [(date(int(y), int(m), int(start or day)), date(int(y), int(m), int(day)))]
    year = int(capture(r"\b(20\d\d)\b", q) or today.year)
    months = {
        (int(y or year), int(m))
        for m, y in re.findall(r"(?:tháng |và )(\d{1,2})\b(?:(?:/| năm )(\d{4}))?", q)
    }
    if "tháng này" in q:
        months.add((today.year, today.month))
    return [month_range(y, m) for y, m in sorted(months)] or [(None, None)]
