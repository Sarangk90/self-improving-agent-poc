"""The company data the tools search.

The application has its own in data/company.json. In an eval, the dataset brings the data,
so that every test starts from known facts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

COMPANY_FILE = Path(__file__).parent / "data" / "company.json"


@dataclass(frozen=True)
class Record:
    company: str
    field: str
    period: str
    value: str


@dataclass(frozen=True)
class CompanyData:
    records: list[Record]
    documents: dict[str, str]  # title -> text
    handbook: dict[str, str]
    directory: dict[str, str]


def load_company_data() -> CompanyData:
    return read_company_data(json.loads(COMPANY_FILE.read_text()))


def read_company_data(file: dict) -> CompanyData:
    return CompanyData(
        records=[Record(**row) for row in file["records"]],
        documents=read_texts(file["documents"]),
        handbook=read_texts(file["handbook"]),
        directory=read_texts(file["directory"]),
    )


def read_texts(rows: list[dict]) -> dict[str, str]:
    return {row["title"]: row["text"] for row in rows}
