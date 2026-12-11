"""Deterministic document adapters. Evidence retains raw layout and text."""
import csv
import io
import re
from typing import Annotated, Literal
from zipfile import BadZipFile, ZipFile

import pymupdf
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, Field

from app.edi.contracts import CSVLocator, PDFLocator, XLSXLocator

SourceFormat = Literal["csv", "xlsx", "pdf"]
MAX_CELLS = 100_000


class DocumentError(ValueError):
    pass


class EvidenceCell(BaseModel):
    locator: Annotated[CSVLocator | PDFLocator | XLSXLocator, Field(discriminator="kind")]
    raw_text: str
    row: int | None = None
    column: int | None = None


class MetadataObservation(BaseModel):
    field: Literal["year_label", "scope_label", "currency_label"]
    text: str
    evidence_index: int


class DocumentIR(BaseModel):
    schema_version: Literal[1] = 1
    parser_version: Literal["m1-v1"] = "m1-v1"
    format: SourceFormat
    evidence: list[EvidenceCell]
    observations: list[MetadataObservation] = Field(default_factory=list)
    scan_pages: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def parse_document(content: bytes, format: SourceFormat) -> DocumentIR:
    try:
        result = {"csv": parse_csv, "xlsx": parse_xlsx, "pdf": parse_pdf}[format](content)
        result.observations = metadata_observations(result.evidence)
        return result
    except (ValueError, TypeError, csv.Error, OSError, BadZipFile, InvalidFileException, pymupdf.FileDataError, KeyError, SyntaxError) as exc:
        if isinstance(exc, DocumentError):
            raise
        raise DocumentError("invalid_file") from exc


def metadata_observations(evidence: list[EvidenceCell]) -> list[MetadataObservation]:
    observations = []
    scope_labels = {"hợp nhất", "riêng lẻ", "consolidated", "separate"}
    for index, cell in enumerate(evidence):
        label = cell.raw_text.strip()
        if cell.row == 1 and re.fullmatch(r"20[0-9]{2}", label):
            field = "year_label"
        elif label.casefold() in scope_labels:
            field = "scope_label"
        elif label.casefold() in {"vnd", "triệu vnd", "nghìn vnd", "đồng"}:
            field = "currency_label"
        else:
            continue
        observations.append(MetadataObservation(field=field, text=label, evidence_index=index))
    return observations


def add_cell(cells: list[EvidenceCell], locator, raw_text: str, row=None, column=None) -> None:
    if len(cells) == MAX_CELLS or len(raw_text) > 32_768:
        raise DocumentError("structure_limit")
    cells.append(EvidenceCell(locator=locator, raw_text=raw_text, row=row, column=column))


def parse_csv(content: bytes) -> DocumentIR:
    text = content.decode("utf-8-sig")
    if "\x00" in text:
        raise DocumentError("invalid_file")
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    cells: list[EvidenceCell] = []
    width = None
    for row_no, row in enumerate(rows, 1):
        if row_no > 100_000:
            raise DocumentError("structure_limit")
        if not row:
            continue
        if width is None:
            width = len(row)
            if width < 2 or any(not header.strip() for header in row):
                raise DocumentError("unsupported_csv_layout")
        if len(row) != width:
            raise DocumentError("unsupported_csv_layout")
        for col_no, raw in enumerate(row, 1):
            add_cell(cells, CSVLocator(kind="csv", row=row_no, column=col_no), raw, row_no, col_no)
    if not cells:
        raise DocumentError("unsupported_csv_layout")
    return DocumentIR(format="csv", evidence=cells)


def parse_xlsx(content: bytes) -> DocumentIR:
    with ZipFile(io.BytesIO(content)) as archive:
        members = archive.infolist()
        if len(members) > 2_000 or sum(item.file_size for item in members) > 100 * 1024 * 1024:
            raise DocumentError("structure_limit")
        names = {item.filename.lower() for item in members}
        if any("vbaproject" in name or name.startswith("xl/externallinks/") for name in names):
            raise DocumentError("unsupported_active_content")
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
    cells: list[EvidenceCell] = []
    warnings = set()
    try:
        if len(workbook.worksheets) > 20:
            raise DocumentError("structure_limit")
        for sheet in workbook.worksheets:
            for row_no, row in enumerate(sheet.iter_rows(), 1):
                if row_no > 100_000 or len(row) > MAX_CELLS:
                    raise DocumentError("structure_limit")
                for col_no, cell in enumerate(row, 1):
                    if cell.value is None:
                        continue
                    if cell.data_type == "f":
                        warnings.add("formula_requires_review")
                    locator = XLSXLocator(kind="xlsx", sheet=sheet.title, a1_range=f"{get_column_letter(col_no)}{row_no}")
                    add_cell(cells, locator, str(cell.value), row_no, col_no)
    finally:
        workbook.close()
    return DocumentIR(format="xlsx", evidence=cells, warnings=sorted(warnings))


def parse_pdf(content: bytes) -> DocumentIR:
    if not content.startswith(b"%PDF-"):
        raise DocumentError("invalid_file")
    cells: list[EvidenceCell] = []
    scans = []
    with pymupdf.open(stream=content, filetype="pdf") as document:
        if document.needs_pass:
            raise DocumentError("unsupported_encrypted_pdf")
        if not 0 < len(document) <= 300:
            raise DocumentError("structure_limit")
        for page in document:
            blocks = [block for block in page.get_text("blocks", sort=True) if block[6] == 0 and block[4].strip()]
            if not blocks:
                scans.append(page.number)
                continue
            for table_no, table in enumerate(page.find_tables().tables):
                for row_no, (boxes, values) in enumerate(zip(table.rows, table.extract()), 1):
                    for col_no, (box, raw) in enumerate(zip(boxes.cells, values), 1):
                        if box is not None:
                            locator = PDFLocator(kind="pdf", page_index=page.number, bbox=box,
                                                 cell_id=f"t{table_no}:r{row_no}:c{col_no}")
                            add_cell(cells, locator, raw or "", row_no, col_no)
            for block in blocks:
                locator = PDFLocator(kind="pdf", page_index=page.number, bbox=block[:4], cell_id=f"b{block[5]}")
                add_cell(cells, locator, block[4])
    return DocumentIR(format="pdf", evidence=cells, scan_pages=scans,
                      warnings=["scan_requires_ocr"] if scans else [])
