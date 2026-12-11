"""Typed financial contracts, independent of ingestion and review workflows."""
import re
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Metric = Literal["revenue_net", "profit_after_tax_total", "total_assets", "total_liabilities", "total_equity"]
NumericFormat = Literal["vi", "decimal_point"]
CATALOG_VERSION = "vas-mvp-v1"
CATALOG = {
    "revenue_net": ("flow", ("doanh thu tài chính", "doanh thu trước giảm trừ")),
    "profit_after_tax_total": ("flow", ("lợi nhuận trước thuế", "lợi nhuận thuộc cổ đông công ty mẹ")),
    "total_assets": ("stock", ("tài sản ngắn hạn", "tài sản dài hạn")),
    "total_liabilities": ("stock", ("nợ vay", "nợ ngắn hạn")),
    "total_equity": ("stock", ("vốn góp", "lợi nhuận chưa phân phối")),
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class FlowPeriod(Contract):
    kind: Literal["flow"]
    start: date
    end: date

    @model_validator(mode="after")
    def ordered(self):
        if self.end < self.start:
            raise ValueError("Flow end precedes start")
        return self


class StockPeriod(Contract):
    kind: Literal["stock"]
    as_of: date


class PDFLocator(Contract):
    kind: Literal["pdf"]
    page_index: int = Field(ge=0)
    cell_id: str | None = Field(default=None, min_length=1)
    bbox: tuple[float, float, float, float] | None = None

    @model_validator(mode="after")
    def locatable(self):
        if self.cell_id is None and self.bbox is None:
            raise ValueError("PDF evidence requires a cell or bounding box")
        if self.bbox:
            left, top, right, bottom = self.bbox
            if min(left, top) < 0 or right <= left or bottom <= top:
                raise ValueError("Invalid PDF bounding box")
        return self


class XLSXLocator(Contract):
    kind: Literal["xlsx"]
    sheet: str = Field(min_length=1)
    a1_range: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]*(?::[A-Z]{1,3}[1-9][0-9]*)?$")


class CSVLocator(Contract):
    kind: Literal["csv"]
    row: int = Field(ge=1)
    column: int = Field(ge=1)


class Evidence(Contract):
    document_version: UUID
    locator: Annotated[PDFLocator | XLSXLocator | CSVLocator, Field(discriminator="kind")]


class FinancialContext(Contract):
    entity: str = Field(min_length=1)
    metric: Metric
    catalog_version: Literal["vas-mvp-v1"] = CATALOG_VERSION
    period: Annotated[FlowPeriod | StockPeriod, Field(discriminator="kind")]
    scope: Literal["consolidated", "separate"]
    regime: Literal["VAS"]
    currency: Literal["VND"]

    @model_validator(mode="after")
    def metric_period(self):
        if CATALOG[self.metric][0] != self.period.kind:
            raise ValueError("Period kind does not match the catalog")
        return self


class Candidate(Contract):
    raw_value: str = Field(max_length=128)
    numeric_format: NumericFormat | None = None
    raw_unit: Literal["VND", "thousand_VND", "million_VND", "billion_VND"] | None
    multiplier: Literal[1, 1000, 1000000, 1000000000] | None
    value_vnd: Decimal | None = Field(max_digits=38, decimal_places=6)
    context: FinancialContext | None
    value_evidence: Evidence
    period_evidence: Evidence | None
    unit_evidence: Evidence | None


class ApprovedFact(Candidate):
    model_config = ConfigDict(revalidate_instances="always")

    numeric_format: NumericFormat
    raw_unit: Literal["VND", "thousand_VND", "million_VND", "billion_VND"]
    multiplier: Literal[1, 1000, 1000000, 1000000000]
    value_vnd: Decimal = Field(max_digits=38, decimal_places=6)
    context: FinancialContext
    period_evidence: Evidence
    unit_evidence: Evidence

    @model_validator(mode="after")
    def complete_evidence(self):
        if self.multiplier != {
            "VND": 1, "thousand_VND": 1000, "million_VND": 1000000, "billion_VND": 1000000000
        }[self.raw_unit]:
            raise ValueError("Multiplier contradicts unit")
        versions = {ref.document_version for ref in (self.value_evidence, self.period_evidence, self.unit_evidence)}
        if len(versions) != 1:
            raise ValueError("Approved facts require a source value and consistent evidence")
        return self

    @model_validator(mode="after")
    def consistent_amount(self):
        lexeme = self.raw_value.strip()
        pattern = {
            "vi": r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]+)?",
            "decimal_point": r"[0-9]+(?:\.[0-9]+)?",
        }[self.numeric_format]
        match = re.fullmatch(rf"(?:([+-]?)(?P<plain>{pattern})|\((?P<negative>{pattern})\))", lexeme)
        if not match:
            raise ValueError("Raw amount is invalid for the declared numeric format")
        amount = match["plain"] or match["negative"]
        if self.numeric_format == "vi":
            amount = amount.replace(".", "").replace(",", ".")
        sign = "-" if match[1] == "-" or match["negative"] is not None else ""
        with localcontext() as ctx:
            ctx.prec = len(amount) + 10
            normalized = Decimal(sign + amount) * self.multiplier
        if self.value_vnd != normalized:
            raise ValueError("Normalized VND must equal the signed raw amount times the unit multiplier")
        return self
