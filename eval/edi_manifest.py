"""Private benchmark manifest validation before parser tuning."""
from typing import Literal

from pydantic import BaseModel, Field


class ManifestRow(BaseModel):
    issuer: str = Field(min_length=1)
    report_family: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    rights_reference: str = Field(min_length=1)
    rights_verified: Literal[True]
    split: Literal["development", "holdout"]
    annotation_version: str = Field(min_length=1)


def validate_split(rows: list[ManifestRow]) -> None:
    dev = [row for row in rows if row.split == "development"]
    holdout = [row for row in rows if row.split == "holdout"]
    for field in ("issuer", "report_family", "sha256"):
        if {getattr(row, field) for row in dev} & {getattr(row, field) for row in holdout}:
            raise ValueError(f"Split overlap for {field}")
    if len({r.report_family for r in dev}) < 20 or len({r.report_family for r in holdout}) < 10:
        raise ValueError("Benchmark requires 20 development and 10 holdout report families")
    if len({row.issuer for row in holdout}) < 5:
        raise ValueError("Holdout requires at least five issuers")
    if len({row.sha256 for row in rows}) != len(rows):
        raise ValueError("Duplicate checksum in manifest")
