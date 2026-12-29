"""The application on its own: the live version answers one question.

uv run python -m research_agent "What was Alderpoint's revenue in Q2 2031?"
"""

from __future__ import annotations

import argparse
import sys

from research_agent.agent import Agent
from research_agent.company_data import load_company_data
from research_agent.errors import NotAllowedError
from research_agent.memory import MemorySearch
from research_agent.model import Budget, connect
from research_agent.version_store import VERSIONS_FOLDER, VersionStore

MAX_USD = 0.10


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("question")
    question = parser.parse_args().question

    store, client = VersionStore(VERSIONS_FOLDER), connect()
    version = store.get(store.live())
    agent = Agent(version, load_company_data(), client, Budget(MAX_USD), MemorySearch(client))
    print(agent.ask(question).answer)


if __name__ == "__main__":
    try:
        main()
    except NotAllowedError as error:
        sys.exit(f"Stopped: {error}")
