"""Extract specific facts from the verified FPT 2024 annual report layout."""
import hashlib
import re
from pathlib import Path

import pymupdf

from app.ingest.parse_hpg_pdf import HPG_2024_SHA256, parse_hpg
from app.schemas import Fact, ParsedReport

FPT_2024_SHA256 = "fc9f2c52317e6690ac723266d7d892328cf2c362b3f23e7f88c4fca403c94b52"
# PDF page numbers, row code and label as printed in the source.
ROWS = (
    (150, "270", "TỔNG TÀI SẢN", "total_assets", "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT"),
    (151, "300", "NỢ PHẢI TRẢ", "liabilities", "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT"),
    (152, "410", "Vốn chủ sở hữu", "equity", "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT"),
    (153, "10", "Doanh thu thuần về bán hàng và cung cấp dịch vụ (10 = 01 – 02)", "revenue", "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT"),
    (154, "60", "Lợi nhuận sau thuế TNDN (60 = 50 – 51 – 52)", "net_profit", "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT"),
)
AMOUNT = r"\d{1,3}(?:\.\d{3})+"


def extract_values(text: str, code: str, label: str, statement: str) -> tuple[int, int]:
    if statement not in text or not re.search(r"2024\s+VND\s+2023\s+VND", text):
        raise ValueError("Không xác định được báo cáo, thứ tự năm hoặc đơn vị VND")
    row = rf"(?m)^{re.escape(code)}\s*\n{re.escape(label)}[^\n]*\n"
    # Some lines include a note reference or a 'Phân bổ cho' label before the values.
    pattern = row + rf"(?:[^\n]*\n){{0,2}}?\s*({AMOUNT})\s*\n\s*({AMOUNT})(?=\s|$)"
    matches = re.findall(pattern, text)
    if len(matches) != 1:
        raise ValueError(f"Không xác định duy nhất hai giá trị cho dòng {code}: {label}")
    return tuple(int(value.replace(".", "")) for value in matches[0])


def parse_pdf(path: Path) -> ParsedReport:
    raw = path.read_bytes()
    if len(raw) > 100 * 1024 * 1024:
        raise ValueError("PDF vượt quá 100 MB")
    digest = hashlib.sha256(raw).hexdigest()
    if digest == HPG_2024_SHA256:
        return ParsedReport(filename=path.name, file_hash=digest, facts=parse_hpg(raw))
    if digest != FPT_2024_SHA256:
        raise ValueError("Chưa có cấu hình trích xuất cho PDF này; xem docs/DATA_CONTRACTS.md")
    facts = []
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            if document.is_encrypted or len(document) < 154:
                raise ValueError("PDF mã hóa hoặc thiếu trang")
            for page, code, label, metric, statement in ROWS:
                current, previous = extract_values(document[page - 1].get_text(), code, label, statement)
                for period, value in ((2024, current), (2023, previous)):
                    facts.append(Fact(ticker="FPT", period=period, scope="consolidated", metric=metric, value=value, unit="VND", source_sheet="PDF", source_row=page))
    except pymupdf.FileDataError as exc:
        raise ValueError("Không đọc được PDF") from exc
    return ParsedReport(filename=path.name, file_hash=digest, facts=facts)
