from io import BytesIO

import pymupdf
import pytest
from openpyxl import Workbook

from app.edi.document_ir import DocumentError, parse_document


def test_multisheet_evidence_keeps_formula_literal():
    workbook = Workbook()
    workbook.active.title = "Balance"
    workbook.active.append(["Assets", 125])
    workbook.create_sheet("Notes").append(["Estimate", "=1+2"])
    file = BytesIO()
    workbook.save(file)
    result = parse_document(file.getvalue(), "xlsx")
    assert result.warnings == ["formula_requires_review"]
    assert [(item.locator.sheet, item.locator.a1_range, item.raw_text) for item in result.evidence] == [
        ("Balance", "A1", "Assets"), ("Balance", "B1", "125"),
        ("Notes", "A1", "Estimate"), ("Notes", "B1", "=1+2"),
    ]


def test_pdf_text_and_scan_page_locators():
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), "Financial statement 2024")
        document.new_page()
        content = document.tobytes()
    result = parse_document(content, "pdf")
    assert result.scan_pages == [1]
    assert result.evidence[0].locator.page_index == 0
    assert result.evidence[0].locator.bbox
    assert result.evidence[0].raw_text.strip() == "Financial statement 2024"


def test_csv_keeps_column_and_values_without_normalizing():
    result = parse_document(b'label,2023,2024\n"Net revenue","1.234","(2.345)"\n', "csv")
    assert [(entry.text, entry.evidence_index) for entry in result.observations] == [("2023", 1), ("2024", 2)]
    assert result.evidence[-1].locator.column == 3
    assert result.evidence[-1].raw_text == "(2.345)"
    with pytest.raises(DocumentError, match="unsupported_csv_layout"):
        parse_document(b"header,period\n1\n", "csv")


def test_pdf_table_in_worker_keeps_cell_geometry_and_comparative_headers():
    import subprocess
    import sys

    from app.edi.document_ir import DocumentIR

    with pymupdf.open() as document:
        page = document.new_page()
        for x in (72, 200, 300):
            page.draw_line((x, 70), (x, 131))
        for y in (70, 90, 110, 131):
            page.draw_line((72, y), (300, y))
        for point, text in [
            ((80, 85), "Metric"), ((205, 85), "2024"),
            ((80, 105), "Revenue"), ((205, 105), "125"),
            ((80, 125), "Assets"), ((205, 125), "250"),
        ]:
            page.insert_text(point, text)
        content = document.tobytes()
    response = subprocess.run([sys.executable, "-m", "app.edi.parse_worker", "pdf"],
                              input=content, capture_output=True, timeout=30, check=True)
    result = DocumentIR.model_validate_json(response.stdout)
    assert ("2024", "year_label") in [(item.text, item.field) for item in result.observations]
    cell, = [entry for entry in result.evidence if (entry.row, entry.column) == (2, 2)]
    assert cell.raw_text == "125"
    assert cell.locator.bbox is not None
