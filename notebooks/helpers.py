"""What every notebook in this folder needs. Import it first."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# A notebook starts in its own folder. The code it uses is one folder up.
ROOT = Path(__file__).parent.parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEXT = {"type": "string"}
TEXTS = {"type": "array", "items": TEXT}
NUMBER = {"type": "number"}


def record(**fields) -> dict:
    """The JSON schema of an object with exactly these fields."""
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def ask_json(model, instructions: str, data: dict, **fields) -> dict:
    """Give a model some data, and get back an answer with exactly these fields."""
    reply = model.call(
        instructions=instructions,
        input=json.dumps(data, indent=1),
        text={
            "format": {
                "type": "json_schema",
                "name": "answer",
                "strict": True,
                "schema": record(**fields),
            }
        },
    )
    return json.loads(reply.output_text)
