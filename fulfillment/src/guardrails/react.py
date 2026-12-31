"""Model-facing projections. Raw rows and authority stay on the MCP side."""

import re
from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, create_model

from guardrails.datasets import POLICIES, visible_fields
from guardrails.policy import Denied
from guardrails.privacy import CONTACT
from tools.mcp_contract import RESTRICTED_VALUES


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def proposal_schema(name, args):
    # Bind only public operation parameters. Never expose rows, IDs, free text or principals.
    fields = {}
    for key in ("mode", "field", "group", "comparison", "format"):
        value = args.get(key)
        if value is not None:
            if not isinstance(value, str) or not re.fullmatch("[a-z_]+", value):
                raise Denied()
            if value not in RESTRICTED_VALUES:
                fields[key] = (Literal[value], ...)
    if name == "filter_data" and type(args.get("value")) in (int, float):
        threshold = args["value"]
        if 0 <= threshold <= 744:
            fields["value"] = (Literal[threshold], ...)
    return create_model(name, __base__=Proposal, **fields) if fields else Proposal


def inspection_schema(datasets):
    return create_model(
        "InspectDataset",
        __base__=Proposal,
        dataset=(Literal[tuple(["all", *sorted(datasets)])], "all"),
    )


def model_schemas(documents, role):
    schemas = {}
    for doc in documents:
        dataset = doc.dataset_type
        visible = visible_fields(dataset, doc.fields, doc.approved, role)
        safe = set(visible).intersection(POLICIES.get(dataset, {})) - RESTRICTED_VALUES
        if safe:
            schemas[dataset] = sorted(safe)
    return schemas


def checked_schema(value, scope):
    expected = {key: sorted(set(fields)) for key, fields in scope.items()}
    if value != expected:
        raise Denied()
    return expected


def check_result(value):
    if isinstance(value, dict):
        if RESTRICTED_VALUES.intersection(value):
            raise Denied()
        for key, item in value.items():
            if CONTACT.search(key):
                raise Denied()
            check_result(item)
    elif isinstance(value, list):
        for item in value:
            check_result(item)
    elif isinstance(value, str) and CONTACT.search(value):
        raise Denied()


def observation(name, args, value):
    if name == "get_schema":
        return checked_schema(value, args["schemas"])
    if name not in {"search_datasets_by_date", "search_documents"}:
        check_result(value)
    elif name == "search_documents":
        if value.get("citation") not in args["document_ids"]:
            raise Denied()
        check_result(value["data"])
    elif not set(value) <= {item["document_id"] for item in args["documents"]}:
        raise Denied()
    if name == "export_data":
        if value != {"format": args["format"], "rows": args["rows"]}:
            raise Denied()
        return {"row_count": len(args["rows"]), "format": args["format"]}
    if name == "generate_chart":
        if value != {"chart": "bar", "series": args["series"]}:
            raise Denied()
        return {"group_count": len(args["series"])}
    if args.get("mode") in {"group", "count"} and isinstance(value, dict):
        return {"group_count": len(value)}
    if isinstance(value, list):
        return {"row_count": len(value)}
    if isinstance(value, dict) and isinstance(value.get("rows"), list):
        return {"row_count": len(value["rows"])}
    return {"completed": True}


UNVERIFIED_ANSWER = "Chưa xác minh được câu diễn giải. Bạn có thể xem dữ liệu bên dưới."


def answer_facts(data):
    if (
        set(data) == {"section", "day_next_month"}
        and data["section"] == "Chốt kỳ"
        and type(day := data["day_next_month"]) is int
        and 1 <= day <= 31
    ):
        return {"day_next_month": day}
    if (
        set(data) == {"delta"}
        and type(delta := data["delta"]) in (int, float, Decimal)
        and isfinite(delta)
    ):
        return {"delta": format(Decimal(str(delta)), "+f")}
    return None


def matches_answer_facts(text, facts):
    # Match the whole sentence so a correct value cannot mask an extra claim.
    text = " ".join(text.casefold().split())
    if "day_next_month" in facts:
        match = re.fullmatch(
            r"(?:"
            r"(?:hạn )?chốt (?:kỳ|báo cáo) (?:là |sẽ |được thực hiện )?"
            r"(?:vào )?ngày (?P<day>0?[1-9]|[12][0-9]|3[01])"
            r" (?:của )?tháng (?:sau|kế tiếp|tiếp theo)"
            r"|ngày (?P<short_day>0?[1-9]|[12][0-9]|3[01]) (?:của )?tháng (?:sau|kế tiếp|tiếp theo)"
            r")[.!]?",
            text,
        )
        return bool(match and int(match["day"] or match["short_day"]) == facts["day_next_month"])
    match = re.fullmatch(
        r"(?:(?:mức )?chênh lệch(?: (?:tồn kho|số lượng tồn kho))?(?: là)?"
        r"|(?:tồn kho |số lượng tồn kho )?(?:đã )?(?P<direction>tăng|giảm))?"
        r" ?(?P<amount>[+−-]?[0-9]+(?:[.,][0-9]+)?) đơn vị[.!]?",
        text,
    )
    if not match:
        return False
    amount = match["amount"].replace("−", "-").replace(",", ".")
    value = Decimal(amount)
    direction = match["direction"]
    return (
        (amount.startswith(("+", "-")) or value == 0)
        and value == Decimal(facts["delta"])
        and (
            direction is None
            or (direction == "tăng" and value > 0)
            or (direction == "giảm" and value < 0)
        )
    )


def answer_options(data):
    if set(data) == {"start", "end"}:
        start = date.fromisoformat(data["start"]).strftime("%d/%m/%Y")
        end = date.fromisoformat(data["end"]).strftime("%d/%m/%Y")
        return [
            f"Từ {start} đến {end}.",
            f"Kỳ tra cứu bắt đầu ngày {start} và kết thúc ngày {end}.",
        ]
    if set(data) == {"local", "timezone"} and data["timezone"] == "Asia/Ho_Chi_Minh":
        stamp = datetime.fromisoformat(data["local"]).strftime("%H:%M ngày %d/%m/%Y")
        return [f"Giờ Việt Nam hiện tại là {stamp}.", f"Hiện tại là {stamp} theo giờ Việt Nam."]
    if data.get("format") in ("csv", "xlsx") and data.get("rows"):
        fact = f"tệp {data['format'].upper()} gồm {len(data['rows'])} dòng"
        return [f"Đã tạo {fact}.", f"Bạn có thể tải {fact} bên dưới."]
    if data.get("chart") == "bar":
        count = len(data["series"])
        return [f"Biểu đồ gồm {count} nhóm.", f"Bạn có thể so sánh {count} nhóm trên biểu đồ."]
    if isinstance(data.get("rows"), list):
        count = len(data["rows"])
        return [f"Tìm thấy {count} dòng.", f"Bảng kết quả gồm {count} dòng."]
    for key, label, unit in (
        ("hours", "Tổng số giờ", "giờ"),
        ("vnd", "Tổng số tiền", "VND"),
        ("units", "Sản lượng", "đơn vị"),
        ("hours_notice", "Thời gian báo trước", "giờ"),
        ("working_days", "Thời gian nghỉ", "ngày làm việc"),
    ):
        amount = data.get(key)
        if type(amount) in (int, float) and not CONTACT.search(str(amount)):
            return [
                f"{label} là {amount} {unit}.",
                f"{label} theo dữ liệu hiện có là {amount} {unit}.",
            ]
    return ["Kết quả tra cứu", "Bạn có thể xem kết quả bên dưới."]
