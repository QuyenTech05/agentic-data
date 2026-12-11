"""Local Streamlit interface for reviewed financial facts."""
import hashlib
import tempfile
from pathlib import Path

import psycopg
import streamlit as st

from app.db import connect, initialize
from app.ingest.pipeline import ingest
from app.ingest.review import approve
from app.metrics import METRICS
from app.query.parse_question import parse_question
from app.query.templates import SQL, lookup, pending_ids

st.set_page_config(page_title="Trợ lý báo cáo tài chính", page_icon="📊", layout="wide")
st.title("📊 Trợ lý báo cáo tài chính")
st.caption("Nạp báo cáo, đối chiếu nguồn và tra cứu các giá trị đã duyệt.")


def pending_facts():
    with connect() as conn:
        initialize(conn)
        return conn.execute("""SELECT f.id, f.ticker, f.period, f.scope, f.metric, f.value_vnd,
            d.filename, d.file_hash, f.source_sheet, f.source_row FROM facts f
            JOIN documents d ON d.id=f.document_id WHERE f.status='pending' ORDER BY f.id""").fetchall()


def source_path(row):
    # Never construct an arbitrary path from a stored filename or serve a different file.
    name = row["filename"]
    if Path(name).name != name:
        return None
    for directory in (Path("data/raw"), Path("data/synthetic")):
        path = directory / name
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == row["file_hash"]:
            return path
    return None


def source_label(row):
    if row["source_sheet"] == "PDF":
        return f"{row['filename']} · trang PDF {row['source_row']}"
    return f"{row['filename']} · {row['source_sheet']} · dòng {row['source_row']}"


def show_ingest():
    st.subheader("Nạp báo cáo")
    st.info("CSV/XLSX theo mẫu; PDF hiện hỗ trợ hai báo cáo FPT và Hòa Phát 2024 đã cấu hình.")
    upload = st.file_uploader("Chọn báo cáo", type=["csv", "xlsx", "pdf"], max_upload_size=100)
    if st.button("Nạp vào hàng đợi", disabled=upload is None, type="primary"):
        try:
            # Keep the original basename for source tracking, inside a temporary directory.
            name = Path(upload.name).name
            if name != upload.name or not name:
                raise ValueError("Tên file không hợp lệ")
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / name
                path.write_bytes(upload.getvalue())
                with connect() as conn:
                    initialize(conn)
                    result = ingest(path, conn)
            st.success(f"Đã nạp {result['pending']} giá trị vào hàng đợi duyệt.")
            st.caption("Giữ bản gốc để đối chiếu; file tải lên không được lưu tự động.")
        except (ValueError, OSError, psycopg.Error) as exc:
            st.error(f"Không nạp được báo cáo: {exc}")


def show_review():
    st.subheader("Duyệt số liệu")
    try:
        rows = pending_facts()
    except (ValueError, OSError, psycopg.Error) as exc:
        st.error(f"Không kết nối được cơ sở dữ liệu: {exc}")
        return
    if not rows:
        st.success("Không có số liệu đang chờ duyệt.")
        return
    st.caption(f"{len(rows)} giá trị đang chờ duyệt. Hãy đối chiếu với bản gốc trước khi xác nhận.")
    options = {row["id"]: row for row in rows}
    requested_id = st.session_state.pop("requested_review_id", None)
    if requested_id is not None:
        st.session_state["review_selection"] = requested_id if requested_id in options else None
        if requested_id not in options:
            st.info(f"Bản ghi #{requested_id} không còn trong hàng đợi duyệt.")
    elif st.session_state.get("review_selection") not in options:
        st.session_state["review_selection"] = None
    chosen = st.selectbox(
        "Chọn giá trị",
        options,
        index=None,
        key="review_selection",
        format_func=lambda key: f"#{key} · {options[key]['ticker']} · {options[key]['period']} · {METRICS.get(options[key]['metric'], (options[key]['metric'],))[0]} · {options[key]['scope']}",
    )
    if chosen is None:
        return
    row = options[chosen]
    left, right = st.columns(2)
    with left:
        st.metric("Giá trị hiện tại (VND)", f"{row['value_vnd']:,}")
        st.write("Nguồn:", source_label(row))
        st.caption(f"SHA-256: {row['file_hash']}")
    with right:
        path = source_path(row)
        if path:
            st.download_button("Tải file gốc để đối chiếu", path.read_bytes(), file_name=path.name, key=f"source-{chosen}")
        else:
            st.warning("Không tìm thấy bản gốc khớp hash trong data/raw hoặc data/synthetic.")
    with st.form(f"review_form_{chosen}"):
        reviewer = st.text_input("Tên người duyệt")
        correction = st.text_input("Giá trị sau khi đối chiếu (VND)", value=str(row["value_vnd"]), help="Dùng dấu chấm cho số thập phân; không dùng dấu phân tách hàng nghìn.")
        confirmed = st.checkbox("Tôi đã đối chiếu giá trị với tài liệu gốc")
        submit = st.form_submit_button("Xác nhận duyệt", type="primary")
    if submit:
        try:
            if not confirmed:
                raise ValueError("Hãy xác nhận đã đối chiếu với tài liệu gốc")
            with connect() as conn:
                result = approve(conn, chosen, reviewer, correction)
            st.session_state["review_notice"] = f"Đã duyệt #{result['id']}."
            st.rerun()
        except (ValueError, OSError, psycopg.Error) as exc:
            st.error(f"Không duyệt được: {exc}")


def open_review(fact_id):
    st.session_state["requested_review_id"] = fact_id
    st.session_state["active_tab"] = "Duyệt số liệu"


def show_ask():
    st.subheader("Tra cứu số liệu")
    st.caption("Chọn câu hỏi mẫu hoặc nhập câu hỏi của bạn. Chỉ hiển thị số đã duyệt.")
    examples = [
        f"{aliases[0].capitalize()} hợp nhất của {ticker} năm {year}"
        for year in (2024, 2023)
        for ticker in ("FPT", "HPG")
        for aliases in METRICS.values()
    ]

    def fill_question():
        example = st.session_state["question_example"]
        if example:
            st.session_state["question_text"] = example
            st.session_state["question_example"] = None

    st.selectbox(
        "Câu hỏi mẫu",
        examples,
        index=None,
        placeholder="Chọn câu hỏi về FPT hoặc Hòa Phát, năm 2024 hoặc 2023",
        key="question_example",
        on_change=fill_question,
    )
    with st.form("question_form"):
        question = st.text_input("Câu hỏi", placeholder="Doanh thu hợp nhất của FPT năm 2024", key="question_text")
        submitted = st.form_submit_button("Tra cứu", type="primary")
    if submitted:
        try:
            parsed = parse_question(question)
            with connect() as conn:
                rows = lookup(conn, parsed)
                waiting = pending_ids(conn, parsed) if not rows else []
            with st.expander("Câu truy vấn"):
                st.code(SQL, language="sql")
                st.caption(f"Tham số: {parsed.ticker}, {parsed.period}, {parsed.scope}, {parsed.metric}")
            if not rows:
                if waiting:
                    st.info("Số liệu phù hợp đang chờ duyệt.")
                    for fact_id in waiting:
                        st.button(f"Mở bản ghi #{fact_id} để duyệt", on_click=open_review, args=(fact_id,))
                else:
                    st.info("Không tìm thấy số liệu phù hợp với câu hỏi.")
                return
            row = rows[0]
            st.metric(f"{METRICS[parsed.metric][0].capitalize()} · {parsed.ticker} · {parsed.period}", f"{row['value_vnd']:,} VND")
            st.write("Nguồn:", source_label(row))
            st.caption(f"SHA-256: {row['file_hash']}")
        except (ValueError, OSError, psycopg.Error) as exc:
            st.error(f"Không tra cứu được: {exc}")


if "review_notice" in st.session_state:
    st.success(st.session_state.pop("review_notice"))

ask_tab, review_tab, ingest_tab = st.tabs(
    ["Tra cứu", "Duyệt số liệu", "Nạp báo cáo"], key="active_tab", on_change="rerun"
)
with ask_tab:
    show_ask()
with review_tab:
    show_review()
with ingest_tab:
    show_ingest()
