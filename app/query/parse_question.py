import re

from app.metrics import METRICS
from app.schemas import Question


def parse_question(text: str) -> Question:
    # Keep the supported grammar narrow: extra conditions must never be ignored.
    match = re.fullmatch(
        r"\s*(.+?)\s+(hợp nhất|riêng lẻ)\s+của\s+([A-Z][A-Z0-9]{1,11})\s+năm\s+((?:19|20)\d{2}|2100)\s*\??\s*",
        text,
        flags=re.IGNORECASE,
    )
    if not match or not re.fullmatch(r"[A-Z][A-Z0-9]{1,11}", match.group(3)):
        raise ValueError("Dùng mẫu: <chỉ tiêu> <hợp nhất|riêng lẻ> của <MÃ> năm <năm>")
    label, scope, ticker, year = match.groups()
    matches = [code for code, aliases in METRICS.items() if label.lower() in aliases]
    if len(matches) != 1:
        raise ValueError("Chỉ tiêu không có trong từ điển")
    return Question(ticker=ticker, period=int(year), scope="consolidated" if scope.lower() == "hợp nhất" else "separate", metric=matches[0])
