"""Plans for systems a test writes into a temporary tree (STANDARD.md §10.2)."""

import json
from collections.abc import Iterable
from pathlib import Path

CALLS = ("info", "setup", "commit", "prove", "verify", "perturb", "mutate_reply")


def write_plan(repo: Path, system: str, kind: str, profiles: Iterable[str]) -> None:
    """systems/<system>/plan.yaml naming every call's limit on each profile: 60 s for prove,
    30 s for the rest, the fake adapter's own."""
    limits = {p: {c: 60 if c == "prove" else 30 for c in CALLS} for p in profiles}
    plan = {"schema": "plan/1", "system": system, "kind": kind, "time_limits_s": limits}
    (repo / "systems" / system / "plan.yaml").write_text(json.dumps(plan))
