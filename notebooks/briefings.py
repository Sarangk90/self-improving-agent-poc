"""The companies, drafts and reviews for notebook 5, and the checks that need no model."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

SAVED = json.loads(Path(__file__).with_name("briefings.json").read_text())

CITATION = r"\[(\d+)\]"
# A sentence, or a few, up to and including the citations that follow.
CITED_TEXT = rf"(.*?)((?:\s*{CITATION})+)[.;]?"


@dataclass(frozen=True)
class Company:
    name: str
    split: str  # "dev" or "test"
    documents: list[dict]  # title and text
    facts: list[str]  # what a briefing has to tell, written by a person

    def sources(self, numbers: list[int] | None = None) -> str:
        """The documents with their numbers, all of them or only some."""
        return "\n\n".join(
            f"[{number}] {document['title']}\n{document['text']}"
            for number, document in enumerate(self.documents, 1)
            if numbers is None or number in numbers
        )


@dataclass(frozen=True)
class Draft:
    company: Company
    text: str


@dataclass(frozen=True)
class Claim:
    text: str
    sources: list[int]


COMPANIES = {
    row["company"]: Company(row["company"], row["split"], row["documents"], row["facts"])
    for row in SAVED["companies"]
}


def split_into_claims(briefing: str) -> list[Claim]:
    """Cut a briefing after each citation. Text after the last one has no source."""
    claims = [
        Claim(tidy(match[1]), [int(number) for number in re.findall(CITATION, match[2])])
        for match in re.finditer(CITED_TEXT, briefing, re.DOTALL)
    ]
    rest = tidy(re.sub(CITED_TEXT, "", briefing, flags=re.DOTALL))
    return claims + ([Claim(rest, [])] if rest else [])


def tidy(text: str) -> str:
    return " ".join(text.replace("**", "").split()).strip("-• ")


def numbers_in(text: str) -> set[float]:
    return {float(number) for number in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def find_untraceable(claim: Claim, company: Company) -> str:
    """Says what code can't find in the cited documents. Empty if it finds everything."""
    if not claim.sources:
        return "no source"
    if max(claim.sources) > len(company.documents):
        return "the source doesn't exist"
    missing = numbers_in(claim.text) - numbers_in(company.sources(claim.sources))
    return (
        f"not in the source: {', '.join(f'{number:g}' for number in sorted(missing))}"
        if missing
        else ""
    )
