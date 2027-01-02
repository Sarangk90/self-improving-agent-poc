"""The application on its own: it answers one question with the live config.

uv run python -m research_agent "What was Alderpoint's revenue in Q2 2031?"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from research_agent.agent import Agent
from research_agent.company_data import load_company_data
from research_agent.config import load_config
from research_agent.errors import NotAllowedError
from research_agent.memory import MemorySearch
from research_agent.model import Budget, connect

MAX_USD = 0.10
SAMPLE_DATA = Path("sample_data/company.json")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("question")
    parser.add_argument("--data", type=Path, default=SAMPLE_DATA, help="a file with company data")
    args = parser.parse_args()

    client, data = connect(), load_company_data(args.data)
    agent = Agent(load_config(), data, client, Budget(MAX_USD), MemorySearch(client))
    print(agent.run(args.question).answer)


if __name__ == "__main__":
    try:
        main()
    except NotAllowedError as error:
        sys.exit(f"Stopped: {error}")
