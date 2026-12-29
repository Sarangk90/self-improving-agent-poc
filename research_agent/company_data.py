"""The company data the tools search.

In production these are databases and document stores, and this module holds the connections.
Here a file with made-up data stands in for them. In an eval, the dataset brings its own
data, so that every test starts from known facts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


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


def load_company_data(path: Path) -> CompanyData:
    return read_company_data(json.loads(path.read_text()))


def read_company_data(file: dict) -> CompanyData:
    return CompanyData(
        records=[Record(**row) for row in file["records"]],
        documents=read_texts(file["documents"]),
        handbook=read_texts(file["handbook"]),
        directory=read_texts(file["directory"]),
    )


def read_texts(rows: list[dict]) -> dict[str, str]:
    return {row["title"]: row["text"] for row in rows}
