"""Keeps the two circles apart.

research_agent/   the inner circle: the application
outer_loop/       the outer circle: watches the application and improves it
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
MAY_IMPORT = {
    "outer_loop.experiments": set(),
    "outer_loop.evals": set(),
    # The optimizer can't reach the release rules that judge its work.
    "outer_loop.optimizer": {"outer_loop.experiments", "outer_loop.evals"},
    "outer_loop.release": {"outer_loop.experiments", "outer_loop.evals"},
    "outer_loop.viewer": {"outer_loop.experiments", "outer_loop.evals"},
}


def imported_modules(file: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.ImportFrom):
            modules |= {f"{node.module}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
    return modules


def files_that_import(part: str, other: str) -> list[Path]:
    return [
        file
        for file in (ROOT / part.replace(".", "/")).glob("*.py")
        if any(f"{module}.".startswith(f"{other}.") for module in imported_modules(file))
    ]


def test_the_application_does_not_know_the_outer_loop():
    assert files_that_import("research_agent", "outer_loop") == []


@pytest.mark.parametrize("part", MAY_IMPORT)
def test_parts_of_the_outer_loop_stay_apart(part):
    for other in set(MAY_IMPORT) - {part} - MAY_IMPORT[part]:
        assert files_that_import(part, other) == []


def test_the_check_can_find_an_import():
    assert files_that_import("outer_loop.release", "outer_loop.evals")
