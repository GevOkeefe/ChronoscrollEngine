"""Read the bundled System Reference Document data in ``app/var/srd``."""

import json
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "var" / "srd"
LOADED: set[Path] = set()  # the tests check that no data file goes unused


@cache
def load(name: str, edition: str = "2014") -> tuple[dict, ...]:
    """All records of one data file, such as ``load("Monsters")``. Treat as read-only."""
    path = ROOT / edition / f"5e-SRD-{name}.json"
    LOADED.add(path)
    return tuple(json.loads(path.read_text(encoding="utf-8")))


def text(record: dict) -> str:
    """A record's description as one block of text (the editions name it differently)."""
    value = record.get("desc") or record.get("description") or ""
    return value if isinstance(value, str) else "\n".join(value)


def key_for(name: str) -> str:
    """The app's key for a name: ``Hunter's Mark`` becomes ``hunters_mark``."""
    return name.lower().replace("'", "").replace("’", "").replace("/", " ").replace(" ", "_")
