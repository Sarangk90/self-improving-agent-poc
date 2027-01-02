"""The city and the requests for notebook 0, and the check that needs no model."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from helpers import TEXT, record

SAVED = json.loads(Path(__file__).with_name("trips.json").read_text())

# What a plan looks like. The model can only name places that exist.
PLACE_NAMES = [place["name"] for place in SAVED["places"]]
STOP = record(place={"type": "string", "enum": PLACE_NAMES}, start=TEXT, end=TEXT)
STOPS = {"type": "array", "items": STOP}

MOST_STOPS_GENTLE = 4  # three places and lunch
FEWEST_STOPS_FULL = 6


@dataclass(frozen=True)
class Request:
    text: str
    kind: str  # "gentle" or "full"


FIRST_REQUEST = Request(**SAVED["first_request"])
NEW_REQUESTS = [Request(**row) for row in SAVED["new_requests"]]


def list_places() -> str:
    return "\n".join(
        f"- {place['name']} ({place['area']}): {place['about']} About {place['minutes']} minutes."
        for place in SAVED["places"]
    )


def fits(request: Request, plan: dict) -> bool:
    """Does the plan have a sensible number of stops for this group?"""
    stops = len(plan["stops"])
    if request.kind == "gentle":
        return stops <= MOST_STOPS_GENTLE
    return stops >= FEWEST_STOPS_FULL
