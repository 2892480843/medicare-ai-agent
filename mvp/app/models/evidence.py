from typing import Literal

from pydantic import BaseModel

EvidenceSource = Literal[
    "drug_label", "guide", "paper_en", "paper_cn",
    "trial", "meeting", "fallback_nmpa", "cache",
]


class Evidence(BaseModel):
    source: EvidenceSource
    title: str
    snippet: str
    url: str | None = None
    relevance: float = 0.0
    raw: dict | None = None
