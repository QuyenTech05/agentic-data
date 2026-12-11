"""Local Streamlit client for M1 job status and source evidence."""
from uuid import UUID

import httpx
import streamlit as st

API = "http://127.0.0.1:8000/api/v1"

st.title("Tài liệu EDI")
token = st.text_input("Mã truy cập local", type="password")
workspace_input = st.text_input("Mã workspace")
uploaded = st.file_uploader("Chọn tài liệu", type=["pdf", "xlsx", "csv"])
source = st.text_input("Nguồn tài liệu")
classification = st.selectbox("Phân loại", ["restricted", "internal", "public"])
if st.button("Nạp tài liệu", disabled=not (token and workspace_input and uploaded and source)):
    try:
        workspace = UUID(workspace_input.strip())
        with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=40) as client:
            response = client.post(
                f"/workspaces/{workspace}/documents",
                files={"file": (uploaded.name, uploaded.getvalue())},
                data={"source": source, "security_class": classification},
            )
            response.raise_for_status()
            st.session_state["edi_job"] = response.json()["job_id"]
    except (ValueError, httpx.HTTPError):
        st.error("Không thể nạp tài liệu.")
job_input = st.text_input("Mã tác vụ", key="edi_job")
if token and job_input:
    try:
        job = UUID(job_input.strip())
        with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=10) as client:
            response = client.get(f"/jobs/{job}")
            response.raise_for_status()
            result = response.json()
            st.text(f"Trạng thái: {result['status']}")
            if result["reason"]:
                st.text(f"Lý do: {result['reason']}")
            if result["observations"]:
                st.json(result["observations"])
            count = result["evidence_count"]
            if count:
                index = st.number_input("Vị trí bằng chứng", 1, count)
                item = client.get(f"/jobs/{job}/evidence/{index - 1}")
                item.raise_for_status()
                evidence = item.json()
                st.json(evidence["evidence"]["locator"])
                st.text(evidence["evidence"]["raw_text"])
            if st.button("Tải bản gốc"):
                url = f"/documents/{result['document_id']}/versions/{result['version_id']}/source"
                original = client.get(url)
                original.raise_for_status()
                st.session_state["edi_original"] = (str(job), original.content)
            if st.session_state.get("edi_original", (None,))[0] == str(job):
                st.download_button("Lưu bản gốc", st.session_state["edi_original"][1], file_name="edi-original")
    except (ValueError, httpx.HTTPError):
        st.error("Không thể mở tác vụ hoặc tài liệu.")
