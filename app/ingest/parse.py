import csv
import hashlib
import io
from pathlib import Path

from openpyxl import load_workbook

from app.schemas import Fact, ParsedReport

HEADERS = ("ticker", "period", "scope", "metric", "value", "unit")
MAX_BYTES = 20 * 1024 * 1024


def parse(path: Path) -> ParsedReport:
    if path.suffix.lower() == ".pdf":
        from app.ingest.parse_pdf import parse_pdf
        return parse_pdf(path)
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError("File vượt quá 20 MB")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        sheet = "CSV"
    elif suffix == ".xlsx":
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
        try:
            if len(book.worksheets) != 1:
                raise ValueError("XLSX phải có đúng một sheet")
            sheet = book.active.title
            rows = list(book.active.iter_rows(values_only=True))
        finally:
            book.close()
    else:
        raise ValueError("Chỉ hỗ trợ CSV, XLSX theo mẫu và PDF được cấu hình")
    if not rows or tuple(rows[0]) != HEADERS:
        raise ValueError("Sai tiêu đề hoặc thứ tự cột")
    facts = []
    for number, row in enumerate(rows[1:], 2):
        if len(row) != len(HEADERS) or any(v is None or str(v).strip() == "" for v in row):
            raise ValueError(f"Dòng {number}: thiếu hoặc thừa cột")
        if any(isinstance(v, str) and v.startswith("=") for v in row):
            raise ValueError(f"Dòng {number}: không hỗ trợ công thức")
        try:
            facts.append(Fact(**dict(zip(HEADERS, row)), source_sheet=sheet, source_row=number))
        except ValueError as exc:
            raise ValueError(f"Dòng {number}: {exc}") from exc
    return ParsedReport(filename=path.name, file_hash=hashlib.sha256(raw).hexdigest(), facts=facts)
