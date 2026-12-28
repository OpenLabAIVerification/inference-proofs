"""Synthetic Level 1 records for the checks and board tests (STANDARD.md). Not results.

`Tree(root)` copies `levels/L1.yaml`, its beacon record and the schema tree into `root`,
writes a reference file of the profiles (§4.6), each system's `system.yaml`
(forbidden flags, base, prover identity and W' digest, §11.1) and claim card (read at the pin,
with a security level and a proved precision, §4.4), and holds the level as the tree read from
the file.
`session(...)` writes one session's run directory in the shape the runner records under a
level (`manifest.level` with the constants it used (§3.1), `manifest.session.slot`,
`manifest.identity`, `manifest.profile.prover`, the device metrics of `prove`,
`verify-trace/<proof_id>.json` and a re-verify on verifier-cpu-hosted), its manifest a valid
`manifest/1` eligible for the release (§5.1) unless the test edits it (`manifest_edit`);
`controls(...)` builds a `controls.json` whose C1, C2, C3 and P1 trials the test chooses, each
record made at the row's identity; `fidelity(...)` stores a rung's fidelity run records (§7.1),
which the checks and the board read; `top_token(...)` stores a rung's top-token scoring
(§4.2 #16), which FIDELITY tests the sessions' replies on against the bar (§7.3).
"""

import copy
import hashlib
import json
import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from iproofs.controls import seeded_index
from iproofs.level import constant_digests
from iproofs.provenance import file_digest

ROOT = Path(__file__).resolve().parents[4]
RELEASE = "v1.0"
RUNG = "llama-3.1-8b"
SYSTEM = "sash"
WORKLOAD = "l1-l31-8b-p512-o512"
SEED = "0x0123456789abcdef"
OUTPUT = 512
NS = 1_000_000_000
REJECT = "rejected"
# the prover base, identity and W' digest every system.yaml names (§11.1)
BASE_REPOSITORY = "ghcr.io/example/prover"
BASE = f"{BASE_REPOSITORY}@sha256:{'ab' * 32}"
IDENTITY = "sha256:" + "1d" * 32
W_PRIME = "sha256:" + "cd" * 32
PINS = {
    "base": {"repository": BASE_REPOSITORY, "digest": BASE.split("@")[1]},
    "identity": {"session": IDENTITY},
    "w_prime": W_PRIME,
}  # system.yaml's (§11.1)
SHAPE = {"prompt_tokens": 512, "output_tokens": OUTPUT, "batch_size": 1,
         "batches_per_session": 5, "context_window": 1024}  # fmt: skip
PROFILE = "prover-h200-hosted"  # every session's prover profile
SECURITY = "at most 2^-128 per reply"  # the claim cards' stated security level
# a valid manifest/1 under a level, the base of every session's manifest
MANIFEST = json.loads((ROOT / "schema/manifest/examples/valid/level-session.json").read_text())


class Tree:
    """A repository holding only what `iproofs.checks` and `iproofs.board` read."""

    def __init__(self, root: Path) -> None:
        self.root = root
        for rel in ("levels/L1.yaml", "levels/L1-beacon.json", "schema"):
            src, dst = ROOT / rel, root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
        (root / "reference").mkdir()
        gpu = {"model": "NVIDIA H200", "form_factor": "SXM", "count": 1}
        (root / "reference/v1.0.yaml").write_text(yaml.safe_dump({
            "profiles": {PROFILE: {"gpu": dict(gpu)},
                         "serving-h200x1-hosted": {"gpu": dict(gpu)},
                         "verifier-cpu-hosted": {"gpu": None,
                                                 "cpu": {"logical_cpus": 16}}}}))  # fmt: skip
        for system in ("sash", "flashprove", "other"):
            path = root / "systems" / system / "system.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(yaml.safe_dump({"forbidden_flags": ["--unsound-skip-"], **PINS}))
            self.claim_card(system)
            self.properties(system, properties2(system=system))
        self.level: dict[str, object] = yaml.safe_load((root / "levels/L1.yaml").read_text())
        self.digest = file_digest(root / "levels/L1.yaml")

    def level_block(self, rung: str = RUNG) -> dict[str, object]:
        """The `level` block a record made on `rung` under this level stores (§3.1)."""
        return {"id": "L1", "digest": self.digest, "rung": rung,
                "constants": constant_digests(self.root, self.level, rung)}  # fmt: skip

    def add_system(self, rung: str, system: str, workload: str) -> None:
        """Put `system` on `rung` in the level tree (the file and its digest are unchanged)."""
        for r in self.level["rungs"]:  # type: ignore[attr-defined]
            if r["id"] == rung:
                r["workloads"][system] = workload
        systems = self.level["systems"]
        assert isinstance(systems, dict)
        systems[system] = {"model_change": "c"}

    def claim_card(self, system: str, **fields: object) -> str:
        """The digest of `systems/<system>/claim.yaml`, written when missing or when `fields`
        replace some of its keys (§5.1: the card a session names is the one in force). The card
        is read at the pin and states a security level and a proved precision (§4.4)."""
        path = self.root / "systems" / system / "claim.yaml"
        if not path.is_file() or fields:
            path.parent.mkdir(parents=True, exist_ok=True)
            found = yaml.safe_load(path.read_text()) if path.is_file() else None
            card = found or {
                "schema": "claim/1", "system": system, "configuration": "default",
                "card_version": 1, "upstream": {"repo": REPO, "commit": PIN},
                "security": {"level": SECURITY},
                "sources": {"security.level": f"https://github.com/{REPO}/blob/{PIN}/README.md#L1"},
                "precision": {"scope": "all", "bits": 16, "quote": "weights in bf16",
                              "source": f"https://github.com/{REPO}/blob/{PIN}/README.md#L2"},
            }  # fmt: skip
            path.write_text(yaml.safe_dump({**card, **fields}))
        return file_digest(path)

    def workload(self, workload: str, batch_size: int = 1) -> None:
        """`workloads/<workload>.yaml` holding the proving batch the row reads (§4.2 #6)."""
        path = self.root / "workloads" / f"{workload}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump({"id": workload, "shape": {"batch_size": batch_size}}))

    def properties(self, system: str, doc: dict[str, object] | None) -> None:
        """`systems/<system>/properties.yaml`: `doc` with the Level 1 statement unless
        it holds its own; None removes the file."""
        path = self.root / "systems" / system / "properties.yaml"
        if doc is None:
            path.unlink(missing_ok=True)
            return
        upstream = doc.get("upstream")
        commit = upstream.get("commit") if isinstance(upstream, dict) else PIN
        doc = {"level_statement": level_statement(commit=str(commit)), **doc}
        path.write_text(json.dumps(doc))

    def run_dir(self, system: str, run_id: str) -> Path:
        return self.root / "results" / RELEASE / system / run_id


def trial(
    outcome: str, k: int, mutation: dict[str, object] | None = None, position: str | None = None
) -> dict[str, object]:
    """A trial as the runner records it under a level: `detail.twin`, and `detail.position`
    on C1 trials only."""
    detail: dict[str, object] = {"twin": {"verdict": "accept", "raw_exit_code": 0}}
    if position is not None:
        detail["position"] = position
    return {"seed_index": k, "mutation": mutation or {}, "verdict": None, "outcome": outcome,
            "raw_exit_code": 1, "raw_last_line": "", "seconds": 1.0, "detail": detail}  # fmt: skip


def interior(k: int) -> int:
    """§6.2: trial k's interior reply position."""
    return seeded_index(SEED, "C1-interior", k, OUTPUT - 2) + 1


def control(cid: str, trials: Sequence[dict[str, object]]) -> dict[str, object]:
    return {"id": cid, "side": "prover" if cid == "P1" else "verifier", "source": "shared",
            "expected": ["rejected"], "twin": {"verdict": "accept", "raw_exit_code": 0},
            "trials": list(trials), "outcome": "rejected", "passed": True,
            "note": None}  # fmt: skip


def controls(  # noqa: PLR0913 (one keyword per control a test varies)
    *,
    p1: Sequence[str] = (REJECT,) * 3,
    c3: Sequence[str] = (REJECT,) * 3,
    c2: Sequence[str] = (REJECT,) * 3,
    first: Sequence[str] = (REJECT,) * 3,
    last: Sequence[str] = (REJECT,) * 3,
    interior_: Sequence[str] = (REJECT,) * 3,
    interior_index: int | None = None,
    perturbed: str = "perturbed",
    omit: Sequence[str] = (),
    made_at: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """A controls.json: each sequence holds the outcomes of trials k = 0, 1, ...; C1 holds its
    three positions as mutated indices (0, R - 1 and the seeded interior one). Every record is
    made at `made_at` (default: the row's identity, its base's verifier and W')."""
    c1 = [
        *(trial(o, k, {"index": 0}, "first") for k, o in enumerate(first)),
        *(trial(o, k, {"index": OUTPUT - 1}, "last") for k, o in enumerate(last)),
        *(trial(o, k, {"index": interior(k) if interior_index is None else interior_index},
                "interior") for k, o in enumerate(interior_)),
    ]  # fmt: skip
    found = {
        "C1": control("C1", c1),
        "C2": control("C2", [trial(o, k, {"position": 3}) for k, o in enumerate(c2)]),
        "C3": control("C3", [trial(o, k) for k, o in enumerate(c3)]),
        "P1": control("P1", [trial(o, k) for k, o in enumerate(p1)]),
    }
    at = dict(made_at or {"session": IDENTITY, "verifier": BASE, "w_prime": W_PRIME})
    return {"schema": "controls/1", "control_seed": SEED,
            "perturbed_commitment": {"commitment_id": perturbed, "model_digest": W_PRIME},
            "controls": [{**c, "identity": at} for cid, c in found.items()
                         if cid not in omit]}  # fmt: skip


def trace(*, opened: Sequence[str] = (), failed: Sequence[str] = (),
          tool: str | None = "strace", gpu: bool = False,
          present: bool = False) -> dict[str, object]:  # fmt: skip
    """A verify-trace/1 record: `opened` model files read, `failed` model files whose open
    failed (ENOENT after removal)."""
    return {"schema": "verify-trace/1", "run_id": "r", "proof_id": "x", "mode": "hosted",
            "tool": tool, "trace": None,
            "opened": [{"path": p, "bytes": 1} for p in opened],
            "failed_opens": list(failed),
            "model_files_opened": [{"path": p, "ok": True} for p in opened]
            + [{"path": p, "ok": False} for p in failed],
            "gpu_devices_opened": [], "gpu_visible": gpu, "model_files_present": present,
            "model_files_removed": True}  # fmt: skip


def session(  # noqa: PLR0913 (one keyword per recorded field a test varies)
    tree: Tree,
    slot: int,
    k: int,
    *,
    system: str = SYSTEM,
    workload: str = WORKLOAD,
    n: int = 5,
    groups: Sequence[tuple[float, int]] = ((100, 1), (110, 1), (120, 1), (130, 1), (140, 1)),
    commit_start: float = 0.0,
    gpus: int = 1,
    failure: dict[str, object] | None = None,
    claimed: int = OUTPUT,
    control_doc: dict[str, object] | None = None,
    traces: dict[str, object] | None = None,
    argv: Sequence[str] = (),
    level: Mapping[str, object] | None = None,
    day: int = 1,
    generation: tuple[float, float] | None = None,
    manifest_edit: Callable[[dict[str, Any]], None] | None = None,
    commit_end: float | None = None,
    prove_start: float | None = 40.0,
    run_edit: Callable[[dict[str, Any]], None] | None = None,
    identity: str = IDENTITY,
    profile: str = PROFILE,
    reverify: str | None = "hosted",
    verifier_cpus: int = 16,
) -> Path:
    """One session's run directory; `groups` lists (release second, replies) per group,
    requests numbered in release order, 1 ms apart inside a group. `prove_start` is the
    `prove.start` event (§4.2 times a further reply from it; None leaves it out); `run_edit`
    edits run.json before it is written (adapter phases, a reused setup); `identity` is the
    digest its manifest's prover identity records (§11.1); `profile` the prover profile it
    ran on. The session's `prove` used 80 % of its GPUs, 1,000 MiB, 200 CPU-seconds and
    2 GiB of host memory, and wrote 1,000,000 B of proof per request. `reverify` is where its
    re-verify ran (`hosted`: on verifier-cpu-hosted, 2 s per proof; `local`: in a container
    on the prover's host; None: no re-verify stored), its verifier bound to `verifier_cpus`."""
    run_id = f"2026-12-{day:02d}-{system}-{workload}-prover-h200-hosted-{k}"
    path = tree.run_dir(system, run_id)
    path.mkdir(parents=True)
    times = [int(t * NS) + i * 1_000_000 for t, size in groups for i in range(size)]
    proofs = [{"proof_id": f"req-{i}", "request_index": i, "release_mono_ns": t,
               "tokens_covered": 1024, "verdict": "accept", "claimed_output": [7] * claimed}
              for i, t in enumerate(times[:n])]  # fmt: skip
    metric = {"value": 2.0, "unit": "s/request", "scope": "verify", "grade": "derived",
              "null_reason": None,
              "source": {"kind": "derivation", "ref": "derive:D-VSPR@0.1.0",
                         "inputs": [f"{run_id}#/metrics/verify_seconds_total"]}}  # fmt: skip

    def measured(value: float, unit: str, scope: str | None = None) -> dict[str, object]:
        return {"value": value, "unit": unit, "scope": scope, "grade": "measured",
                "null_reason": None,
                "source": {"kind": "harness", "ref": f"{run_id}/run.json#/samples"}}  # fmt: skip

    last = max(times[:n], default=0) / NS
    metrics = {
        "verify_seconds_per_request": metric,
        "prove_call_seconds": measured(last - (prove_start or 0.0), "s", "prove.session"),
        "prove_gpu_util_mean": measured(80.0, "%"),
        "prove_gpu_memory_peak": measured(1000.0, "MiB"),
        "prove_cpu_seconds": measured(200.0, "s", "prove.session"),
        "prove_host_memory_peak_anon": measured(2.0 * 2**30, "B"),
        "proof_bytes_per_request": measured(1_000_000.0, "B/request"),
    }
    run = {"schema": "run/1", "run_id": run_id, "system": system, "control": False,
           "status": "failed" if failure else "completed", "failure": failure,
           "events": [{"event": "commit.start", "mono_ns": int(commit_start * NS)},
                      *([] if commit_end is None else
                        [{"event": "commit.end", "mono_ns": int(commit_end * NS)}]),
                      *([] if prove_start is None else
                        [{"event": "prove.start", "mono_ns": int(prove_start * NS)}])],
           "proofs": [] if failure else proofs,
           "metrics": metrics}  # fmt: skip
    if generation is not None:
        run["marks"] = [
            {"name": n, "mono_ns": int(t * NS)}
            for n, t in zip(("generation.start", "generation.end"), generation, strict=True)
        ]
    manifest = copy.deepcopy(MANIFEST)
    manifest.update({"run_id": run_id, "release": RELEASE,
                     "level": dict(level or tree.level_block()),
                     "session": {**manifest["session"], "slot": slot},
                     "workload": {**manifest["workload"], "id": workload},
                     "claim": {"system": system, "configuration": "default", "card_version": 1},
                     "commitment": {**manifest["commitment"], "commitment_id": "honest"},
                     "machine": {"gpu": {"bound_indices": list(range(gpus))},
                                 "cpu": {"model": "AMD EPYC 9654"}},
                     "profile": {**manifest["profile"], "prover": profile},
                     "commands": [{**manifest["commands"][0], "step": "prove",
                                   "argv": ["prove", *argv],
                                   "started_at": f"2026-12-{day:02d}T00:{k:02d}:00Z"}],
                     "identity": {"upstream_commit": "a" * 40, "base": BASE,
                                  "model_digest": manifest["workload"]["model"]["digest"],
                                  "shape": SHAPE, "calls": {}, "digest": identity},
                     })  # fmt: skip
    manifest["proofs"] = [{**MANIFEST["proofs"][0], "proof_id": p["proof_id"],
                           "digest": proof_sha(str(p["proof_id"]))} for p in proofs]  # fmt: skip
    manifest["system"] = {**manifest["system"], "name": system, "adapter_dirty": False,
                          "claim_digest": tree.claim_card(system),
                          "upstream": {"repo": "example/prover", "commit": "a" * 40}}  # fmt: skip
    if manifest_edit is not None:
        manifest_edit(manifest)
    if run_edit is not None:
        run_edit(run)
    (path / "run.json").write_text(json.dumps(run))
    (path / "manifest.json").write_text(json.dumps(manifest))
    if control_doc is not None:
        (path / "controls.json").write_text(json.dumps({**control_doc, "run_id": run_id}))
    (path / "verify-trace").mkdir()
    for p in proofs if not failure else []:
        doc = trace() if traces is None else traces
        (path / "verify-trace" / f"{p['proof_id']}.json").write_text(json.dumps(doc))
    if reverify is not None and not failure:
        hosted = reverify == "hosted"
        machine = {"container": {"execution": "hosted" if hosted else "local"},
                   "verifier_host": "separate" if hosted else "same_as_prover",
                   "cpu": {"bound_verifier": list(range(verifier_cpus))}}  # fmt: skip
        (path / "reverify").mkdir()
        (path / "reverify" / "reverify.json").write_text(json.dumps({
            "run_id": run_id, "host": {"machine": machine}, "profile": "verifier-cpu-hosted",
            "identity": {"session": identity, "verifier": BASE},
            "proofs": [{"proof_id": p["proof_id"], "verdict": "accept", "seconds": 2.0,
                        "proof_digest": proof_sha(str(p["proof_id"])),
                        "trace": f"reverify/verify-trace/{p['proof_id']}.json"}
                       for p in proofs]}))  # fmt: skip
        (path / "reverify" / "verify-trace").mkdir()
        for p in proofs:
            doc = trace() if traces is None else traces
            (path / "reverify" / "verify-trace" / f"{p['proof_id']}.json").write_text(
                json.dumps(doc)
            )
    return path


def reject(path: Path, proof_id: str, verdict: str = "reject", exit_code: int = 2,
           last_line: str = "NOT PASSED") -> None:  # fmt: skip
    """The session at `path` with its re-verify's verdict on `proof_id` set to `verdict`, and
    the verifier's record of that call (`reverify/verifier/<proof id>.json`) holding its exit
    code and last line (§5.1, §6.4)."""
    record = path / "reverify" / "reverify.json"
    doc = json.loads(record.read_text())
    for p in doc["proofs"]:
        if p["proof_id"] == proof_id:
            p["verdict"] = verdict
    record.write_text(json.dumps(doc))
    (path / "reverify" / "verifier").mkdir(exist_ok=True)
    (path / "reverify" / "verifier" / f"{proof_id}.json").write_text(json.dumps(
        {"raw_exit_code": exit_code, "raw_last_line": last_line, "seconds": 2.0,
         "verdict": verdict}))  # fmt: skip


def proof_sha(proof_id: str) -> str:
    """The sha256 a session's manifest records for a proof, and its re-verify verified."""
    return "sha256:" + hashlib.sha256(proof_id.encode()).hexdigest()


def three_sessions(tree: Tree, **kw: object) -> list[Path]:
    """Slots 1 to 3, each complete; the first holds the controls."""
    doc = kw.pop("control_doc", controls())
    return [session(tree, s, s, control_doc=doc if s == 1 else None, **kw)  # type: ignore[arg-type]
            for s in (1, 2, 3)]  # fmt: skip


# each control's matched leading tokens on every prompt (§7.2, a detail): the honest ones above
# the damaged ones
CONTROL_PREFIX = {"reference-2": 510, "q8_0": 480, "q4_k_m": 450, "q3_k_s": 200, "q2_k": 100,
                  "drop-every-4th-block": 50, "smaller-model": 10}  # fmt: skip


def fidelity(
    tree: Tree,
    row: int = OUTPUT,
    *,
    prefix: Mapping[str, int | None] | None = None,
    level: Mapping[str, object] | None = None,
) -> Path:
    """The rung's fidelity run records (§7.1): `fidelity-run.json` made under the tree's level
    (or `level`), a reference whose first `row` tokens are the sessions' token 7 (so every
    reply of a row has `row` matched leading tokens), and each control's replies matching the
    reference on their first `prefix[id]` tokens (CONTROL_PREFIX by default; None: the control
    failed)."""
    base = tree.root / "results" / RELEASE / "fidelity" / RUNG
    (base / "replies").mkdir(parents=True, exist_ok=True)
    prompts = 15  # 3 slots of 5
    reference = [7] * row + [9] * (OUTPUT - row)

    def lines(reply: list[int]) -> str:
        return "".join(json.dumps(reply) + "\n" for _ in range(prompts))

    (base / "reference.jsonl").write_text(lines(reference))
    status: dict[str, dict[str, object]] = {}
    for cid, k in {**CONTROL_PREFIX, **(prefix or {})}.items():
        if k is None:
            status[cid] = {"status": "failed", "cause": "the build failed"}
            continue
        (base / "replies" / f"{cid}.jsonl").write_text(lines(reference[:k] + [11] * (OUTPUT - k)))
        status[cid] = {"status": "ok", "cause": None}
    (base / "status.json").write_text(json.dumps({"controls": status}))
    record = {"schema": "fidelity-run/1", "release": RELEASE, "rung": RUNG,
              "level": dict(level or tree.level_block()), "prompts_digest": "sha256:" + "0" * 64,
              "engine": {"tool": "llama.cpp", "repo": "ggml-org/llama.cpp", "commit": "c" * 40,
                         "image": None},
              "slots": 1, "not_run": {}}  # fmt: skip
    path = base / "fidelity-run.json"
    path.write_text(json.dumps(record))
    return path


def top_token(tree: Tree, prompts: int = 15, row: int = 3) -> Path:
    """The rung's top-token scores (§4.2 #16, §7.4): one run on the fidelity run's prompts and,
    for the reply of OUTPUT tokens 7 (the sessions' own replies) at each of `prompts` prompts,
    the reference's top token 7 at every position but the first 4 - `row`, so each such reply
    matches at `row` of its 4 fresh ones (positions 0 to 3; 75 % by default); for each control's
    stored replies (`fidelity(...)`), the reference's own reply as the top tokens, so a control
    matches at its matched leading tokens (4 of its 8 fresh positions, 50 %, for 4 <= k <= 508:
    the bar). Returns the scores file."""
    from iproofs.top_token import identity_digest, score_key, top_token_dir  # noqa: PLC0415

    fid = tree.root / "results" / RELEASE / "fidelity" / RUNG
    fid.mkdir(parents=True, exist_ok=True)
    if not (fid / "reference.jsonl").is_file():  # `fidelity(...)` may have stored it
        (fid / "reference.jsonl").write_text("".join(json.dumps([7] * OUTPUT) + "\n"
                                                     for _ in range(prompts)))  # fmt: skip
    folder = top_token_dir(tree.root / "results", RELEASE, RUNG)
    folder.mkdir(parents=True)
    identity = {"engine": "llama.cpp", "commit": "c" * 40}
    ident = identity_digest(identity)
    digest = "sha256:" + "0" * 64  # `fidelity(...)`'s prompts_digest
    (folder / "run-llama.cpp-1.json").write_text(json.dumps({
        "identity": identity, "identity_digest": ident, "prompts_digest": digest,
        "started": "2026-12-01T00:00:00Z"}))  # fmt: skip
    top = [0] * (4 - row) + [7] * (OUTPUT - 4 + row)
    lines = [{"key": score_key(ident, digest, i, [7] * OUTPUT), "top": top} for i in range(prompts)]
    reference = json.loads((fid / "reference.jsonl").read_text().splitlines()[0])
    for replies in sorted((fid / "replies").glob("*.jsonl")) if (fid / "replies").is_dir() else ():
        for i, line in enumerate(replies.read_text().splitlines()):
            lines.append({"key": score_key(ident, digest, i, json.loads(line)), "top": reference})
    path = folder / "scores-llama.cpp-1.jsonl"
    path.write_text("".join(json.dumps(x) + "\n" for x in lines))
    return path


# ---------------------------------------------------------------- properties/2 (§8.1)

PIN = "a" * 40  # the manifests' system.upstream.commit
TOOLCHAIN = {"name": "coq", "version": "8.20.0"}  # formal.toolchain of the invented file
REPO = "example/fake-prover"
_SILENT = (False, "not_said", "not_stated", None)
_PLAIN = ("terms", "q_powers", "visible", "axioms", "theorem", "theorem_url", "scope_card")


def quote(text: str, commit: str = PIN, path: str = "README.md") -> dict[str, str]:
    return {"text": text, "url": f"https://github.com/{REPO}/blob/{commit}/{path}#L1"}


def fact(value: object, text: str | None = None, commit: str = PIN) -> dict[str, object]:
    """A fact with one quote, none when the value is silent."""
    silent = value in _SILENT or value == []
    quotes = [] if silent and text is None else [quote(text or f"the publisher says {value}",
                                                       commit)]  # fmt: skip
    return {"value": value, "quotes": quotes}


def _group(
    defaults: Mapping[str, object], overrides: Mapping[str, object], commit: str
) -> dict[str, object]:
    out = dict(defaults)
    for k, v in overrides.items():
        given = isinstance(v, dict) and "value" in v  # already a fact
        out[k] = v if k in _PLAIN or given else fact(v, commit=commit)
    return out


def level_statement(value: bool = True, commit: str = PIN) -> dict[str, object]:
    """An invented Level 1 statement: the publisher states that an accept is the committed
    model's own greedy reply to the prompt (`value` false: the file says it does not)."""
    text = "An accepted proof shows each reply token is the committed model's greedy choice."
    return {"sources_read": ["README.md"],
            "accept_is_model_reply": {"value": value, "quotes": [quote(text, commit)]}}  # fmt: skip


def properties2(
    *,
    commit: str = PIN,
    system: str = SYSTEM,
    bound: Mapping[str, object] | None = None,
    formal: Mapping[str, object] | None = None,
    hiding: Mapping[str, object] | None = None,
    trust: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """An invented properties/2 tree (not a file) whose facts reach green on every statement
    petal; each keyword replaces facts of one group, raw values wrapped as quoted facts (a
    dict with a `value` is taken as a fact as it is)."""
    expr = "2^-130 + 2^-128"
    cell = {"value": "not_stated", "quotes": []}
    b = {"stated": fact(True, f"at most {expr}", commit),
         "expression": fact(expr, f"at most {expr}", commit), "terms": [130, 128],
         "basis": fact("proved", commit=commit), "unit": fact("reply", commit=commit),
         "batch": fact("not_said", commit=commit),
         "adversary": fact("any_prover", commit=commit), "parameters": fact("row", commit=commit),
         "conditions_shown": fact(True, commit=commit),
         "program": fact("stated", commit=commit)}  # fmt: skip
    f = {"reach": fact("verifier_run", commit=commit), "conclusion": fact("model", commit=commit),
         "tool": fact("Coq 8.20", commit=commit),
         "toolchain": fact(TOOLCHAIN, "coq 8.20.0", commit),
         "theorem": "Fake.Verifier.sound",
         "theorem_url": f"https://github.com/{REPO}/blob/{commit}/coq/V.v#L4",
         "trusted_base": fact(["Coq's kernel", "classic"], "Trusted: Coq's kernel and classic.",
                              commit),
         "axioms": ["classic"], "input_code_unverified": fact(False, "parser checked", commit),
         "scope_card": {r: {c: dict(cell) for c in ("protocol", "verifier_run", "prover_run")}
                        for r in ("soundness", "zero_knowledge", "completeness")}}  # fmt: skip
    h = {"stated": fact(True, commit=commit), "verifier_gets_weights": fact(False, "no weights",
                                                                           commit),
         "proof": fact("configuration_run", commit=commit),
         "programs": fact("stated", commit=commit), "visible_listed": fact(True, commit=commit),
         "visible": [{"item": "Each reply.", "tag": "statement_io",
                      "quotes": [quote("Each reply.", commit)]}]}  # fmt: skip
    t = {"rests_on": fact("transparent", commit=commit),
         "publicly_checkable": fact(True, commit=commit)}  # fmt: skip
    sources = ["README.md", "docs/a.md"]
    return {"schema": "properties/2", "system": system, "configuration": "default",
            "upstream": {"repo": REPO, "commit": commit}, "read": "2026-11-13",
            "verifiers": {"run": fact("fake-verify", "run fake-verify", commit),
                          "stated": {"value": None, "quotes": []}},
            "petals": {
                "unforgeable": {"sources_read": sources,
                                "bound": _group(b, bound or {}, commit)},
                "machine_checked": {"sources_read": sources,
                                    "formal": _group(f, formal or {}, commit)},
                "weights_hidden": {"sources_read": sources,
                                   "hiding": _group(h, hiding or {}, commit)},
                "no_trusted_party": {"sources_read": sources,
                                     "trust": _group(t, trust or {}, commit)},
            }}  # fmt: skip


def build(commit: str = PIN, theorem: str = "Fake.Verifier.sound", status: str = "built",
          axioms: tuple[str, ...] = ("classic",), exit_code: int | None = None,
          version: str = TOOLCHAIN["version"],
          repo: str = "example/fake-prover") -> dict[str, object]:  # fmt: skip
    return {"schema": "proof-build/1", "system": SYSTEM,
            "upstream": {"repo": repo, "commit": commit},
            "theorem": {"name": theorem, "url": "https://example.org/t"},
            "toolchain": {"name": TOOLCHAIN["name"], "version": version,
                          "image": "sha256:" + "5" * 64},
            "status": status,
            "exit_code": (0 if status == "built" else 1) if exit_code is None else exit_code,
            "last_lines": ["x"], "axioms_reported": list(axioms)}  # fmt: skip
