import csv
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string
from openpyxl.utils.exceptions import InvalidFileException

from guardrails.datasets import (
    FORMATS,
    POLICIES,
    misplaced_private_fields,
    private_fields,
    same_payment,
)

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 64
MAX_CELL = 1000
CONTACT = re.compile(
    r"(?<!\d)\d{9,19}(?!\d)|\b(?:\+?84|0)(?:[ .-]?\d){9}\b|[\w.+-]+@[\w.-]+\.[a-z]{2,}",
    re.IGNORECASE,
)
SENSITIVE_LABEL = re.compile(
    r"(?:^|\b|_)(?:cccd|cmnd|salary|payroll|lương|căn cước|bank.account|tài khoản ngân hàng|"
    r"national.id|phone.number|số điện thoại|email)(?:$|\b|_)",
    re.IGNORECASE,
)
PRIVATE_FORMATS = {
    "national_id": re.compile(r"[0-9]{12}"),
    "phone_number": re.compile(r"(?:0|\+?84)(?:[ .-]?[0-9]){9}"),
    "bank_account": re.compile(r"[0-9]{6,19}"),
}
COLUMN_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MIMES = {"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"}
SAFE_PART = re.compile(
    r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|"
    r"xl/(?:workbook|styles|sharedStrings)\.xml|xl/_rels/workbook\.xml\.rels|"
    r"xl/worksheets/sheet[0-9]+\.xml|xl/theme/theme[0-9]+\.xml)\Z"
)


class InvalidUpload(ValueError):
    pass


@dataclass(frozen=True)
class Parsed:
    fields: list[str]
    rows: list[dict]
    unknown: list[str]


def sensitive(value):
    return bool(CONTACT.search(value) or SENSITIVE_LABEL.search(value))


def xlsx_rows(blob):
    with ZipFile(BytesIO(blob)) as archive:
        parts = archive.infolist()
        if len(parts) > 32 or sum(part.file_size for part in parts) > 20 * 1024 * 1024:
            raise InvalidUpload("file_too_large")
        if len({part.filename for part in parts}) != len(parts):
            raise InvalidUpload("invalid_format")
        for part in parts:
            root = ElementTree.fromstring(archive.read(part))
            if not SAFE_PART.fullmatch(part.filename):
                if any(sensitive(text) for text in root.itertext()):
                    raise InvalidUpload("sensitive_data")
                raise InvalidUpload("unsupported_workbook")
            if part.filename.startswith("docProps/") and any(
                sensitive(text) for text in root.itertext()
            ):
                raise InvalidUpload("sensitive_data")
            if part.filename.endswith(".rels") and any(
                node.get("TargetMode") == "External" for node in root
            ):
                raise InvalidUpload("unsupported_workbook")
            if part.filename.startswith("xl/worksheets/"):
                for node in root.iter():
                    tag = node.tag.rsplit("}", 1)[-1]
                    if tag in {"f", "hyperlink", "legacyDrawing", "drawing", "oleObjects"}:
                        raise InvalidUpload("unsupported_workbook")
                    if tag == "c" and node.get("r"):
                        column, row_number = coordinate_from_string(node.get("r"))
                        if (
                            row_number > MAX_ROWS + 1
                            or column_index_from_string(column) > MAX_COLUMNS
                        ):
                            raise InvalidUpload("invalid_schema")
                    if tag == "row" and int(node.get("r", "1")) > MAX_ROWS + 1:
                        raise InvalidUpload("invalid_schema")
    workbook = load_workbook(BytesIO(blob), read_only=True, keep_links=False)
    try:
        if len(workbook.worksheets) != 1 or workbook.active.sheet_state != "visible":
            raise InvalidUpload("unsupported_workbook")
        sheet = workbook.active
        if sensitive(sheet.title) or len(workbook.defined_names):
            raise InvalidUpload("unsupported_workbook")
        sheet.reset_dimensions()
        for cells in sheet.iter_rows():
            yield list(cell.value for cell in cells)
    finally:
        workbook.close()


KEY_FIELDS = {
    "HR01": ("employee_id",),
    "HR02": ("employee_id", "work_date", "shift_id"),
    "HR03": ("employee_id", "payroll_month"),
    "AC01": ("invoice_id",),
    "AC02": ("payment_source", "transaction_id"),
    "AC03": ("expense_id",),
    "AC04": ("invoice_id",),
    "FI01": ("department_id", "period"),
    "FI02": ("warehouse_id", "period"),
    "FI03": ("reporting_period",),
    "OP01": ("order_id",),
    "OP02": ("warehouse_id", "sku", "snapshot_time"),
    "OP03": ("employee_id", "work_date", "shift_id"),
}

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIMES = {".xlsx": XLSX_MIME, ".csv": "text/csv", ".docx": DOCX_MIME}


def docx_rows(blob):
    with ZipFile(BytesIO(blob)) as archive:
        parts = archive.infolist()
        if len(parts) > 64 or sum(p.file_size for p in parts) > 20 * 1024 * 1024:
            raise InvalidUpload("file_too_large")
        if len(set(archive.namelist())) != len(parts):
            raise InvalidUpload("invalid_format")
        document = None
        content_type = False
        for part in parts:
            name = part.filename
            if name == "docProps/thumbnail.jpeg":
                continue
            if not name.endswith((".xml", ".rels")):
                raise InvalidUpload("unsupported_document")
            root = ElementTree.fromstring(archive.read(part))
            if name == "[Content_Types].xml":
                content_type = any(
                    node.get("PartName") == "/word/document.xml"
                    and node.get("ContentType") == DOCX_MIME + ".main+xml"
                    for node in root
                )
            if name.endswith(".rels") and any(
                node.get("TargetMode") == "External" for node in root
            ):
                raise InvalidUpload("unsupported_document")
            # Join runs before scanning, including tables, comments and headers.
            paragraphs = [
                "".join(t for t in p.itertext() if t.strip()) for p in root.iter(WORD + "p")
            ]
            body = "\n".join(paragraphs or root.itertext())
            # Referring to a payroll file in prose is distinct from disclosing pay.
            if CONTACT.search(body) or any(
                re.search(r"\d", body[m.start() : m.end() + 80])
                for m in SENSITIVE_LABEL.finditer(body)
            ):
                raise InvalidUpload("sensitive_data")
            if name == "word/document.xml":
                document = root
        if not content_type or document is None or document.tag != WORD + "document":
            raise InvalidUpload("invalid_format")

    rows = []
    section = "Nội dung"
    for paragraph in document.iter(WORD + "p"):
        value = "".join(t.text or "" for t in paragraph.iter(WORD + "t")).strip()
        if not value:
            continue
        style = paragraph.find(f"{WORD}pPr/{WORD}pStyle")
        if style is not None and style.get(WORD + "val", "").startswith("Heading"):
            if len(value) > MAX_CELL:
                raise InvalidUpload("invalid_schema")
            section = value
            continue
        for start in range(0, len(value), MAX_CELL):
            rows.append({"section": section, "content": value[start : start + MAX_CELL]})
            if len(rows) > MAX_ROWS:
                raise InvalidUpload("file_too_large")
    if not rows:
        raise InvalidUpload("invalid_schema")
    return Parsed(["section", "content"], rows, [])


def validate_period(field, kind, value, start, end):
    if kind == "month":
        valid = start.isoformat()[:7] <= value <= end.isoformat()[:7]
    elif kind == "datetime" or field in ("work_date", "invoice_date", "expense_date"):
        valid = start.isoformat() <= value[:10] <= end.isoformat()
    else:
        # Hire dates and invoice due dates can fall outside a snapshot period.
        return
    if not valid:
        raise InvalidUpload("invalid_period")


def normalize(value, kind):
    if kind == "month":
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
            raise InvalidUpload("invalid_schema")
        date.fromisoformat(value + "-01")
        return value
    if kind == "datetime":
        timestamp = datetime.fromisoformat(str(value))
        if timestamp.tzinfo is None:
            raise InvalidUpload("invalid_schema")
        return timestamp.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat()
    if kind == "int":
        if not re.fullmatch(r"[0-9]{1,12}", str(value)):
            raise InvalidUpload("invalid_schema")
        return int(value)
    if kind == "money":
        if not re.fullmatch(r"-?[0-9]{1,18}(?:[.][0-9]{1,2})?", str(value)):
            raise InvalidUpload("invalid_schema")
        return str(Decimal(str(value)))
    if kind == "date":
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value).isoformat()
        raise InvalidUpload("invalid_schema")
    if kind == "decimal":
        number = Decimal(str(value))
        if not number.is_finite() or not 0 <= number <= 24:
            raise InvalidUpload("invalid_schema")
        return str(number)
    if kind == "string" and not isinstance(value, str):
        raise InvalidUpload("invalid_schema")
    return str(value)


def parse(blob, dataset, filename, mime, data_from, data_to):
    extension = FORMATS[dataset]
    if Path(filename).suffix.lower() != extension or (
        mime not in (CSV_MIMES if extension == ".csv" else {MIMES[extension]})
    ):
        raise InvalidUpload("invalid_format")
    if not blob or len(blob) > MAX_BYTES:
        raise InvalidUpload("file_too_large")
    if extension == ".csv" and (b"\x00" in blob or blob.startswith(b"PK\x03\x04")):
        raise InvalidUpload("invalid_format")
    try:
        if extension == ".docx":
            return docx_rows(blob)
        if extension == ".xlsx":
            rows = xlsx_rows(blob)
        else:
            rows = csv.reader(StringIO(blob.decode("utf-8-sig"), newline=""), strict=True)
        header = next(rows, [])
        policy = POLICIES[dataset]
        allowed_private = private_fields(dataset)
        required = {field for field, rule in policy.items() if rule["required"] == "yes"}
        if any(
            isinstance(field, str) and field not in policy and sensitive(field) for field in header
        ):
            raise InvalidUpload("sensitive_data")
        if (
            len(header) > MAX_COLUMNS
            or any(
                not isinstance(field, str) or not COLUMN_NAME.fullmatch(field) for field in header
            )
            or len(header) != len(set(header))
            or not required.issubset(header)
        ):
            raise InvalidUpload("invalid_schema")
        if misplaced_private_fields(dataset, header):
            raise InvalidUpload("sensitive_data")
        unknown = [field for field in header if field not in policy]
        parsed_rows = []
        keys = {}
        for index, row in enumerate(rows):
            if extension == ".xlsx" and len(row) < len(header):
                row = [*row, *([None] * (len(header) - len(row)))]
            if index >= MAX_ROWS or len(row) != len(header):
                raise InvalidUpload("invalid_schema")
            item = {}
            for field, value in zip(header, row, strict=True):
                if value in (None, ""):
                    if field in required:
                        raise InvalidUpload("invalid_schema")
                    item[field] = None
                    continue
                if len(str(value)) > MAX_CELL:
                    raise InvalidUpload("invalid_schema")
                kind = policy.get(field, {}).get("type")
                if field in allowed_private:
                    if not PRIVATE_FORMATS[field].fullmatch(str(value)):
                        raise InvalidUpload("sensitive_data")
                elif kind == "money":
                    # Large VND totals are normal. Block identity/telephone patterns
                    # before Decimal conversion loses significant leading zeros.
                    raw = str(value)
                    if (
                        PRIVATE_FORMATS["national_id"].fullmatch(raw)
                        or PRIVATE_FORMATS["phone_number"].fullmatch(raw)
                        or (raw.startswith("0") and CONTACT.search(raw))
                    ):
                        raise InvalidUpload("sensitive_data")
                elif sensitive(str(value)):
                    raise InvalidUpload("sensitive_data")
                item[field] = normalize(value, kind)
                validate_period(field, kind, item[field], data_from, data_to)
            key = tuple(item[field] for field in KEY_FIELDS[dataset])
            if key in keys:
                if dataset == "AC02" and not same_payment(keys[key], item):
                    raise InvalidUpload("transaction_conflict")
                raise InvalidUpload("duplicate_row")
            keys[key] = item
            parsed_rows.append(item)
        if not parsed_rows:
            raise InvalidUpload("invalid_schema")
        return Parsed(header, parsed_rows, unknown)
    except InvalidUpload:
        raise
    except (
        BadZipFile,
        InvalidFileException,
        DefusedXmlException,
        UnicodeError,
        csv.Error,
        ElementTree.ParseError,
        KeyError,
        RuntimeError,
        IndexError,
        AttributeError,
        OSError,
    ) as error:
        raise InvalidUpload("invalid_format") from error
    except (ValueError, InvalidOperation, TypeError, OverflowError) as error:
        raise InvalidUpload("invalid_schema") from error
