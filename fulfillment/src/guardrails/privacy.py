import re
import unicodedata

CONTACT = re.compile(
    r"(?<!\d)\d{9,19}(?!\d)|\b(?:\+?84|0)(?:[ .-]?\d){9}\b|[\w.+-]+@[\w.-]+\.[a-z]{2,}",
    re.IGNORECASE,
)


def filter_model_query(query: str) -> str:
    normalized = unicodedata.normalize("NFKC", query)
    return CONTACT.sub("[đã ẩn]", normalized)
