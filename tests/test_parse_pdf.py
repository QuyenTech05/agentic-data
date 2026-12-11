from pathlib import Path

import pytest

from app.ingest.parse_pdf import FPT_2024_SHA256, extract_values, parse_pdf


def test_extract_row_values_and_require_expected_context():
    text = "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT\n2024\nVND\n2023\nVND\n270\nTỔNG TÀI SẢN\n1.234.567\n9.876.543\n"
    assert extract_values(text, "270", "TỔNG TÀI SẢN", "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT") == (1234567, 9876543)
    with pytest.raises(ValueError):
        extract_values(text.replace("2023", "2022"), "270", "TỔNG TÀI SẢN", "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT")
    with pytest.raises(ValueError):
        extract_values(text + text, "270", "TỔNG TÀI SẢN", "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT")


def test_unknown_pdf_is_rejected(tmp_path):
    path = tmp_path / "unknown.pdf"
    path.write_bytes(b"%PDF-1.4\n")
    with pytest.raises(ValueError, match="Chưa có cấu hình"):
        parse_pdf(path)


def test_fpt_sample_if_present():
    path = Path("data/raw/FPT-2024-annual.pdf")
    if not path.exists():
        pytest.skip("PDF gốc không nằm trong repository")
    report = parse_pdf(path)
    assert report.file_hash == FPT_2024_SHA256
    actual = {(f.period, f.metric): (f.value_vnd, f.source_row) for f in report.facts}
    # Values manually checked against PDF pages 150–154, not a gold evaluation set.
    assert actual == {
        (2024, "total_assets"): (71999995678620, 150),
        (2023, "total_assets"): (60282827532899, 150),
        (2024, "liabilities"): (36272455573820, 151),
        (2023, "liabilities"): (30349816316666, 151),
        (2024, "equity"): (35724790104800, 152),
        (2023, "equity"): (29930261216233, 152),
        (2024, "revenue"): (62848794351367, 153),
        (2023, "revenue"): (52617900827385, 153),
        (2024, "net_profit"): (9427422530444, 154),
        (2023, "net_profit"): (7788049739616, 154),
    }


def test_hpg_columns_are_matched_by_geometry():
    from app.ingest.parse_hpg_pdf import read_columns

    words = [
        (1000, 100, 1050, 120, "270"),
        (1450, 100, 1600, 120, "1.234.567"),
        (1900, 100, 2050, 120, "9.876.543"),
        (1450, 150, 1600, 170, "8.888.888"),
    ]
    assert read_columns(words, "270") == (1234567, 9876543)
    with pytest.raises(ValueError):
        read_columns(words[:-2], "270")
    with pytest.raises(ValueError):
        read_columns(words + [words[0]], "270")


def test_hpg_sample_if_present():
    path = Path("data/raw/HPG-2024-annual.pdf")
    if not path.exists():
        pytest.skip("PDF gốc không nằm trong repository")
    report = parse_pdf(path)
    actual = {(f.period, f.metric): (f.value_vnd, f.source_row) for f in report.facts}
    # Values manually checked against PDF pages 101–103, not a gold evaluation set.
    assert actual == {
        (2024, "total_assets"): (224489707553981, 101),
        (2023, "total_assets"): (187782586563801, 101),
        (2024, "liabilities"): (109842249570282, 101),
        (2023, "liabilities"): (84946167324422, 101),
        (2024, "equity"): (114647457983699, 102),
        (2023, "equity"): (102836419239379, 102),
        (2024, "revenue"): (138855112131387, 103),
        (2023, "revenue"): (118953027893654, 103),
        (2024, "net_profit"): (12020023621271, 103),
        (2023, "net_profit"): (6800388315081, 103),
    }
