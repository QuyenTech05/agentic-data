"""Private benchmark manifest validation before parser tuning."""
import unicodedata
from collections.abc import Collection, Mapping
from typing import Literal

from pydantic import BaseModel, Field


class ManifestRow(BaseModel):
    issuer: str = Field(min_length=1)
    company_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    report_family: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    rights_reference: str = Field(min_length=1)
    rights_verified: Literal[True]
    split: Literal["development", "holdout"]
    annotation_version: str = Field(min_length=1)


def issuer_key(issuer: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", issuer).casefold().split())


def validate_split(rows: list[ManifestRow], company_registry: Mapping[str, Collection[str]]) -> None:
    """Check canonical IDs against an issuer registry verified independently of the manifest."""
    issuer_ids: dict[str, str] = {}
    for company_id, names in company_registry.items():
        for name in names:
            key = issuer_key(name)
            if not key or issuer_ids.setdefault(key, company_id) != company_id:
                raise ValueError("Company registry contains an empty or ambiguous issuer alias")
    for row in rows:
        if issuer_ids.get(issuer_key(row.issuer)) != row.company_id:
            raise ValueError("Issuer must resolve to its canonical company_id")
    dev = [row for row in rows if row.split == "development"]
    holdout = [row for row in rows if row.split == "holdout"]
    for field in ("company_id", "report_family", "sha256"):
        if {getattr(row, field) for row in dev} & {getattr(row, field) for row in holdout}:
            raise ValueError(f"Split overlap for {field}")
    if len({r.report_family for r in dev}) < 20 or len({r.report_family for r in holdout}) < 10:
        raise ValueError("Benchmark requires 20 development and 10 holdout report families")
    if len({row.company_id for row in holdout}) < 5:
        raise ValueError("Holdout requires at least five companies")
    if len({row.sha256 for row in rows}) != len(rows):
        raise ValueError("Duplicate checksum in manifest")
