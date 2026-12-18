"""Records made before STANDARD.md whose figure was captured by an older method (§11.4).

Such a record keeps counting: the board prints its figure with a note naming the difference,
one step below the figure (web/DEPTH.md). Each note here is derived from the records' own fields
(a manifest that names no prover identity, an empty `run.json#/raw`, a re-verify's bound CPUs,
a controls part's host), never from a list of systems. A figure the records do not hold at all
stays missing (§4.1).
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from iproofs.runview import RunView

# The manifest gained the prover identity (harness d66fd8f0) before the sampler read the cgroup's
# anonymous memory at every sample (c65191fa): every record with no identity read it at every
# second one.
HOST_MEMORY_10HZ = ("peak host memory sampled at 10 Hz: the harness read the job cgroup's "
                    "anonymous memory at every second sample (before commit c65191fa)")  # fmt: skip
SAMPLER_NOT_STORED = ("the sampler's achieved rate and gaps are not stored: the samplers' "
                      "readings name run.json#/raw/prove, which is empty")  # fmt: skip
RAW_NOT_KEPT = ("upstream's raw output was not kept (run.json#/raw is empty), so the adapter's "
                "{phase} phase cannot be read again from upstream's lines")  # fmt: skip
ADAPTER_CLOCK = ("the adapter timed its {phase} phase with its own clock: the plan names no "
                 "upstream line it is read from")  # fmt: skip
FEW_VERIFIER_CPUS = "the verifier was bound to {n} of verifier-cpu-hosted's {m} CPUs"
OWN_JOB_VERIFY = ("verdicts reached in the session's own job on the prover host ({n} CPUs bound), "
                  "not on verifier-cpu-hosted")  # fmt: skip
SESSIONS_ON_PROVER = "the sessions' verdicts were reached in their own job on the prover host"
CONTROLS_ON_PROVER = "{ids}: verdicts reached on the prover host"
PARTS = "controls-parts"  # beside a session's controls.json: the jobs that ran each control


# one difference as found: the figures of §4.2 it touches, its note, the run that shows it
type Found = tuple[tuple[int, ...], str, str]


@dataclass(frozen=True, slots=True)
class CaptureNote:
    """One difference of capture (§11.4): the figures of §4.2 it touches, the note printed with
    them and the runs whose records show it."""

    figures: tuple[int, ...]
    note: str
    runs: tuple[str, ...]

    def tree(self) -> dict[str, object]:
        return {"figures": list(self.figures), "note": self.note, "runs": list(self.runs)}


def legacy(run: RunView) -> bool:
    """§11.4: a record made before STANDARD.md, whose manifest names no prover identity."""
    return not isinstance(run.manifest.get("identity"), dict)


def notes(found: Iterable[Found]) -> list[CaptureNote]:
    """(figures, note, run id) triples as notes, one per figures and note, each with its runs in
    the order found."""
    runs: dict[tuple[tuple[int, ...], str], list[str]] = {}
    for figures, note, run in found:
        seen = runs.setdefault((figures, note), [])
        if run not in seen:
            seen.append(run)
    return [CaptureNote(f, n, tuple(r)) for (f, n), r in runs.items()]


def device(runs: Sequence[RunView]) -> list[Found]:
    """§4.2 #12: the host-memory peak a record made before STANDARD.md sampled at 10 Hz, and the
    sampler summary it did not store."""
    out: list[Found] = []
    for run in runs:
        if not legacy(run):
            continue
        metrics = run.run.get("metrics")
        metrics = metrics if isinstance(metrics, Mapping) else {}
        anon = metrics.get("prove_host_memory_peak_anon")
        if isinstance(anon, Mapping) and anon.get("value") is not None:
            out.append(((12,), HOST_MEMORY_10HZ, run.run_id))
        refs = {str((q.get("source") or {}).get("ref", "")) for q in metrics.values()
                if isinstance(q, Mapping)}  # fmt: skip
        if not run.run.get("raw") and any(r.endswith("#/raw/prove") for r in refs):
            out.append(((12,), SAMPLER_NOT_STORED, run.run_id))
    return out


def split(runs: Sequence[RunView], phase: str, plan_line: bool) -> list[Found]:
    """§4.2 #2, #3, #5 from an adapter-reported generation phase (§4.3): a record made before
    STANDARD.md that kept no raw output, and a phase the plan reads from no upstream line
    (`plan_line` False)."""
    out: list[Found] = []
    for run in runs:
        if not legacy(run):
            continue
        if not run.run.get("raw"):
            out.append(((2, 3, 5), RAW_NOT_KEPT.format(phase=phase), run.run_id))
        if not plan_line:
            out.append(((2, 3, 5), ADAPTER_CLOCK.format(phase=phase), run.run_id))
    return out


def bound_verifier(machine: Mapping[str, object]) -> int | None:
    """The CPUs a machine record bound the verifier to, None where it records none."""
    cpu = machine.get("cpu")
    bound = cpu.get("bound_verifier") if isinstance(cpu, Mapping) else None
    return len(bound) if isinstance(bound, list) and bound else None


def _part_machines(run: RunView) -> dict[str, Mapping[str, object]]:
    """Control id -> the machine of the controls part that ran it (`controls-parts/*/*.json`
    beside the session); none for a suite run in the session's own job."""
    out: dict[str, Mapping[str, object]] = {}
    for path in sorted((run.path / PARTS).glob("*/*.json")):
        doc = json.loads(path.read_text())
        machine = (doc.get("host") or {}).get("machine") or {}
        for c in doc.get("controls") or ():
            if isinstance(c, dict) and isinstance(c.get("id"), str):
                out[c["id"]] = machine
    return out


def _on_prover(machine: Mapping[str, object]) -> bool:
    return bool(machine.get("gpu")) or machine.get("verifier_host") == "same_as_prover"


def checks(counted: Sequence[RunView], with_controls: Sequence[RunView],
           suite: Sequence[str]) -> list[Found]:  # fmt: skip
    """§4.2 #17 for records made before STANDARD.md: counted verdicts reached in the session's
    own job (no re-verify), and the level suite's controls (`suite`) reached on the prover host,
    by the host of the part that ran each, or the session's own for a suite run in its job."""
    out: list[Found] = []
    for run in counted:
        if legacy(run) and run.reverify is None:
            out.append(((17,), SESSIONS_ON_PROVER, run.run_id))
    for run in with_controls:
        if not legacy(run) or not isinstance(run.controls, dict):
            continue
        parts = _part_machines(run)
        own = run.manifest.get("machine")
        own = {**(own if isinstance(own, Mapping) else {}),
               "verifier_host": run.get("manifest", "profile", "verifier_host")}  # fmt: skip
        ran = [str(c.get("id")) for c in run.controls.get("controls") or ()  # type: ignore[attr-defined]
               if isinstance(c, dict) and c.get("id") in suite]  # fmt: skip
        hit = [cid for cid in ran if _on_prover(parts.get(cid, own))]
        if hit:
            out.append(((17,), CONTROLS_ON_PROVER.format(ids=", ".join(hit)), run.run_id))
    return out


def verifier_cpus(reference: Mapping[str, object]) -> int | None:
    """§4.6: the CPUs of `verifier-cpu-hosted` in a reference file's tree."""
    profiles = reference.get("profiles")
    found = profiles.get("verifier-cpu-hosted") if isinstance(profiles, Mapping) else None
    cpu = found.get("cpu") if isinstance(found, Mapping) else None
    n = cpu.get("logical_cpus") if isinstance(cpu, Mapping) else None
    return n if isinstance(n, int) else None
