"""Inspect a PDF before extraction; page numbers are one-based."""
from pathlib import Path

import pymupdf
from pydantic import BaseModel


class PDFPage(BaseModel):
    page: int
    text_characters: int
    possible_statement: bool


class PDFInspection(BaseModel):
    filename: str
    pages: list[PDFPage]
    likely_scanned: bool


def inspect_pdf(path: Path) -> PDFInspection:
    if path.suffix.lower() != ".pdf":
        raise ValueError("Chỉ hỗ trợ file PDF")
    if path.stat().st_size > 100 * 1024 * 1024:
        raise ValueError("PDF vượt quá 100 MB")
    markers = ("bảng cân đối kế toán", "báo cáo tình hình tài chính", "kết quả hoạt động kinh doanh", "lưu chuyển tiền tệ")
    pages = []
    with pymupdf.open(path) as document:
        if document.is_encrypted:
            raise ValueError("PDF được mã hóa")
        if len(document) == 0:
            raise ValueError("PDF không có trang")
        for number, page in enumerate(document, 1):
            content = page.get_text("text")
            lower = content.lower()
            pages.append(PDFPage(page=number, text_characters=len(content.strip()), possible_statement=any(marker in lower for marker in markers)))
    # Image-only pages in mixed documents are still reported individually.
    return PDFInspection(filename=path.name, pages=pages, likely_scanned=all(page.text_characters < 40 for page in pages))
