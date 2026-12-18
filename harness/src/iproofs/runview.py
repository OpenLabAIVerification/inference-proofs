"""One stored run directory, the verdicts that count for it and its eligibility for a release
(STANDARD.md §5.1, §6.4, §13)."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from iproofs.errors import ErrorKind, IProofsError
from iproofs.identity import base_of, of_run
from iproofs.schema import SchemaRegistry

REVERIFY_DIR = "reverify"  # §6.4: the session's re-verify, beside its run.json
REVERIFY_FILE = "reverify.json"
# §11.3: a later re-verify of the same proofs, forced by a change of the verifier's build or
# environment, goes to reverify-2/, reverify-3/, ...; the record of each stays (§12)
LATER_REVERIFY = re.compile(r"reverify-([2-9]|[1-9][0-9]+)")


def reverify_dirs(path: Path) -> list[str]:
    """The run's re-verify directories in the order they were made: reverify/, then each later
    one. A directory counts once it holds its record."""
    later = sorted((int(m.group(1)), d.name) for d in path.glob("reverify-*")
                   if (m := LATER_REVERIFY.fullmatch(d.name)))  # fmt: skip
    names = [REVERIFY_DIR, *(name for _, name in later)]
    return [n for n in names if (path / n / REVERIFY_FILE).is_file()]


def next_reverify_dir(path: Path) -> str:
    """Where a later re-verify of the run goes: reverify-<k>, k one above the last directory
    of either name (a record or not), at least 2."""
    taken = [int(m.group(1)) for d in path.glob("reverify-*")
             if (m := LATER_REVERIFY.fullmatch(d.name))]  # fmt: skip
    return f"reverify-{max([1, *taken]) + 1}"


@dataclass(frozen=True, slots=True)
class RunView:
    """One stored run directory: run.json, manifest.json, and controls.json and the re-verify
    record (§6.4) if present: the last one made (`reverify_dirs`), which a §11.3 row forced, in
    `reverify_dir`."""

    path: Path
    run: dict[str, object]
    manifest: dict[str, object]
    controls: dict[str, object] | None
    reverify: dict[str, object] | None = None
    reverify_dir: str | None = None

    @classmethod
    def read(cls, path: Path) -> "RunView":
        try:
            run = json.loads((path / "run.json").read_text())
            manifest = json.loads((path / "manifest.json").read_text())
        except FileNotFoundError as e:
            raise IProofsError(ErrorKind.CONFIG, f"{path} is not a run directory") from e
        controls = path / "controls.json"
        made = reverify_dirs(path)
        last = made[-1] if made else None
        return cls(path, run, manifest,
                   json.loads(controls.read_text()) if controls.is_file() else None,
                   json.loads((path / last / REVERIFY_FILE).read_text()) if last else None,
                   last)  # fmt: skip

    def get(self, doc: str, *keys: str) -> object:
        node: object = self.run if doc == "run" else self.manifest
        for k in keys:
            node = node.get(k) if isinstance(node, dict) else None
        return node

    @property
    def run_id(self) -> str:
        return str(self.run["run_id"])

    @property
    def reverify_record(self) -> str:
        """The run-relative path of the re-verify record that counts (`reverify/reverify.json`
        when the run has none yet)."""
        return f"{self.reverify_dir or REVERIFY_DIR}/{REVERIFY_FILE}"

    @property
    def ok(self) -> bool:
        return self.run.get("status") == "completed"

    def reverified(self) -> list[dict[str, object]]:
        """§6.4, §11.2: the rows of this run's re-verify that count for it, each proof once: the
        re-verify names this run and its identity, under the verifier build of its base (made
        before STANDARD.md: in the session's own image, §11.4), and verified the bytes whose
        sha256 the manifest records for that proof. None counts without a re-verify."""
        doc = self.reverify
        if doc is None or doc.get("run_id") != self.run_id:
            return []
        made = doc.get("identity")
        if isinstance(made, dict):
            same = (made.get("session"), made.get("verifier")) == (
                of_run(self.manifest), base_of(self.manifest))  # fmt: skip
        else:
            image = doc.get("image")
            same = (image.get("ref") if isinstance(image, dict) else None) == self.get(
                "manifest", "system", "image", "ref")  # fmt: skip
        if not same:
            return []
        digests = {str(p.get("proof_id")): p.get("digest") for p in _rows(self.manifest, "proofs")}
        return [p for p in _rows(doc, "proofs")
                if p.get("proof_digest") is not None
                and p.get("proof_digest") == digests.get(str(p.get("proof_id")))]  # fmt: skip

    def verdicts(self) -> dict[str, str]:
        """Proof id -> the verdict that counts for the run (§6.4): its re-verify's, when it has
        one. Without one, the verdicts its own job reached, except for a counted session made
        under STANDARD.md, which never verifies in its own job: it has none until its re-verify
        is stored. A session made before STANDARD.md verified in its job (§11.4)."""
        if self.reverify is not None:
            rows = self.reverified()
        elif (
            isinstance(self.manifest.get("identity"), dict)
            and self.get("manifest", "session", "slot") is not None
        ):
            rows = []
        else:
            rows = _rows(self.run, "proofs")
        return {str(p["proof_id"]): str(p["verdict"]) for p in rows
                if p.get("proof_id") is not None and p.get("verdict") is not None}  # fmt: skip

    def verified_run(self) -> dict[str, object]:
        """run.json with each proof's verdict the one that counts for it (`verdicts`), for
        readers of accepted replies (§5.1, §7.2)."""
        verdicts = self.verdicts()
        proofs = [{**p, "verdict": verdicts.get(str(p.get("proof_id")))}
                  for p in _rows(self.run, "proofs")]  # fmt: skip
        return {**self.run, "proofs": proofs}


def _rows(doc: Mapping[str, object], key: str) -> list[dict[str, object]]:
    found = doc.get(key)
    return [r for r in found if isinstance(r, dict)] if isinstance(found, list) else []


# ---------------------------------------------------------------- eligibility (§5.1)

# Stable reason strings, shown by the site. A dirty tree, a failed self-test and a claim card
# edited after the run exclude nothing after the fact: the launcher refuses the first two before
# any job, and the third leaves the proof unchanged (§5.1, §11.2).
REASONS = {
    "other_release": "the run belongs to another release",
    "manifest_invalid": "the manifest fails manifest/1 (a pin is not in full form)",
    "base_not_public": "the prover base image is a local build, not a public digest",
}


def ineligible(run: RunView, release: str, registry: SchemaRegistry) -> list[str]:
    """The eligibility reason codes of one run for `release`, in REASONS order (§5.1, §11.1:
    a session counts only when its base digest is public)."""
    base = base_of(run.manifest) or ""
    failed = {
        "other_release": run.manifest.get("release") != release,
        "manifest_invalid": bool(registry.errors("manifest/1", run.manifest)),
        "base_not_public": base.startswith("local/"),
    }
    return [code for code in REASONS if failed[code]]
