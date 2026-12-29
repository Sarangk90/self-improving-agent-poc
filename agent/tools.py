"""The four tools the agent can call.

The records database keeps past results as they were first filed. When a company
corrects a result later, only a press release says so. The descriptions below don't
mention that, and this gap is what makes the agent fail.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# What the model sees in version 1. A later version can change these descriptions.
TOOL_DESCRIPTIONS = {
    "search_documents": "Search published reports and press releases.",
    "query_records": "Look up one field for one company and period in the records database.",
    "search_handbook": "Search the employee handbook.",
    "search_directory": "Search the staff directory for people and their roles.",
}

TOOL_PARAMETERS = {
    "search_documents": {"query": "Search terms"},
    "query_records": {
        "company": "Company name",
        "field": "Field name, such as revenue",
        "period": "Period, such as Q2 2031",
    },
    "search_handbook": {"query": "Search terms"},
    "search_directory": {"query": "Search terms"},
}

IGNORED_WORDS = {"the", "of", "a", "for", "in", "i", "what"}
MAX_SEARCH_RESULTS = 2


@dataclass(frozen=True)
class Record:
    company: str
    field: str
    period: str
    value: str


@dataclass(frozen=True)
class CompanyData:
    """The made-up data behind the tools. Each question set in questions/ has its own."""

    records: list[Record]
    documents: dict[str, str]  # title -> text
    handbook: dict[str, str]
    directory: dict[str, str]


def run_tool(name: str, arguments: dict[str, str], data: CompanyData) -> str:
    """Run the tool the model asked for and return the text it gets back."""
    if name == "search_documents":
        return search(data.documents, arguments["query"])
    if name == "query_records":
        return query_records(data.records, **arguments)
    if name == "search_handbook":
        return search(data.handbook, arguments["query"])
    if name == "search_directory":
        return search(data.directory, arguments["query"])
    raise ValueError(f"There is no tool called {name}.")


def search(texts: dict[str, str], query: str) -> str:
    """Return the entries that share the most words with the query."""
    query_words = words_in(query)
    shared_words = {
        title: len(query_words & words_in(f"{title} {text}")) for title, text in texts.items()
    }
    matches = [title for title in texts if shared_words[title] > 0]
    matches.sort(key=lambda title: (-shared_words[title], title))
    best = matches[:MAX_SEARCH_RESULTS]
    return "\n\n".join(f"[{title}]\n{texts[title]}" for title in best) or "No results."


def query_records(records: list[Record], company: str, field: str, period: str) -> str:
    """Return the record that fits best, or say what is available for this company."""
    of_company = [r for r in records if r.company.lower() in company.lower()]
    of_period = [r for r in of_company if words_in(r.period) <= words_in(period)]

    def fit(record: Record) -> int:
        return len(words_in(record.field) & words_in(field))

    best = max(of_period, key=lambda r: (fit(r), r.company, r.field, r.period), default=None)
    if best and fit(best) > 0:
        return f"{best.company} | {best.field} | {best.period} | {best.value}"
    available = "; ".join(f"{r.field} ({r.period})" for r in of_company)
    return f"No matching record. Available for this company: {available or 'nothing'}"


def words_in(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word.rstrip("s") for word in words} - IGNORED_WORDS


def tool_schemas(descriptions: dict[str, str]) -> list[dict]:
    """Describe the tools in the format the OpenAI API expects."""
    return [tool_schema(name, descriptions[name]) for name in TOOL_PARAMETERS]


def tool_schema(name: str, description: str) -> dict:
    parameters = TOOL_PARAMETERS[name]
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                parameter: {"type": "string", "description": meaning}
                for parameter, meaning in parameters.items()
            },
            "required": list(parameters),
            "additionalProperties": False,
        },
    }
