import pymupdf

from app.ingest.inspect_pdf import inspect_pdf


def test_inspect_text_and_image_only_pages(tmp_path):
    path = tmp_path / "report.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((50, 50), "Financial report " * 5)
    document.new_page()
    document.save(path)
    document.close()
    result = inspect_pdf(path)
    assert not result.likely_scanned
    assert result.pages[0].text_characters >= 40
    assert result.pages[1].text_characters == 0
