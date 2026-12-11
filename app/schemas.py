from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.metrics import METRICS


class Fact(BaseModel):
    ticker: str = Field(pattern=r"^[A-Z0-9]{2,12}$")
    period: int = Field(ge=1900, le=2100)
    scope: Literal["consolidated", "separate"]
    metric: str
    value: Decimal
    unit: Literal["VND", "thousand_VND", "million_VND"]
    source_sheet: str
    source_row: int = Field(ge=2)

    @field_validator("metric")
    @classmethod
    def known_metric(cls, value):
        if value not in METRICS:
            raise ValueError("Chỉ tiêu không có trong từ điển")
        return value

    @field_validator("value")
    @classmethod
    def finite_value(cls, value):
        if not value.is_finite() or abs(value) >= Decimal("1e24"):
            raise ValueError("Giá trị phải hữu hạn và nhỏ hơn 10^24")
        return value

    @property
    def value_vnd(self):
        return self.value * {"VND": 1, "thousand_VND": 1000, "million_VND": 1000000}[self.unit]


class ParsedReport(BaseModel):
    filename: str
    file_hash: str
    facts: list[Fact] = Field(min_length=1)


class Question(BaseModel):
    ticker: str
    period: int
    scope: Literal["consolidated", "separate"]
    metric: str
