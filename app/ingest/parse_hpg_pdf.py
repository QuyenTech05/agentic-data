"""Read numeric columns by their physical position in the HPG 2024 PDF."""
import re

import pymupdf

from app.schemas import Fact

HPG_2024_SHA256 = "4f203765a2c39a14aa8c78838d3b21db5b03f663b2c4490b801d17427830446d"
ROWS = ((101, "270", "total_assets"), (101, "300", "liabilities"), (102, "410", "equity"), (103, "10", "revenue"), (103, "60", "net_profit"))


def read_columns(words, code: str) -> tuple[int, int]:
    anchors = [w for w in words if w[4] == code and 950 < w[0] < 1150]
    if len(anchors) != 1:
        raise ValueError(f"Không xác định duy nhất mã dòng {code}")
    anchor = anchors[0]
    mid = (anchor[1] + anchor[3]) / 2
    amounts = [w for w in words if w[0] > 1400 and abs((w[1] + w[3]) / 2 - mid) < 10 and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", w[4])]
    amounts.sort(key=lambda word: word[0])
    if len(amounts) != 2 or not (1400 < amounts[0][0] < 1700 and 1850 < amounts[1][0] < 2150):
        raise ValueError(f"Không xác định được hai cột số dòng {code}")
    return tuple(int(word[4].replace(".", "")) for word in amounts)


def parse_hpg(raw: bytes) -> list[Fact]:
    facts = []
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        if document.is_encrypted or len(document) < 103:
            raise ValueError("PDF mã hóa hoặc thiếu trang")
        for page, code, metric in ROWS:
            pdf_page = document[page - 1]
            text = pdf_page.get_text()
            statement = "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT" if page < 103 else "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT"
            if statement not in text or "2024" not in text or "VND" not in text or ("1/1/2024" if page < 103 else "2023") not in text:
                raise ValueError(f"Không xác định được báo cáo, kỳ hoặc đơn vị tại trang {page}")
            current, previous = read_columns(pdf_page.get_text("words"), code)
            for period, value in ((2024, current), (2023, previous)):
                facts.append(Fact(ticker="HPG", period=period, scope="consolidated", metric=metric, value=value, unit="VND", source_sheet="PDF", source_row=page))
    return facts
