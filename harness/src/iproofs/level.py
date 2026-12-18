"""Levels (STANDARD.md §3): the level file, its beacon round and the prompt stream of each rung.

A level file `levels/L<k>.yaml` (schema `level/1`) holds the constants of §3 to §9. Its prompts
are `beacon-window/1`: `corpus-window/1` seeded by a public randomness beacon round drawn after
the commit that fixes the constants (§3.2). Each rung draws one stream from that seed: its
slots·N prompts, then its KL windows, then the serving ladder's prompts.

No record is checked against the digest of the whole file (§3.1). A record stores the digests of
the constants it used (`constant_digests`) and counts while they equal the level file's
(`constants_match`). A record made before this rule names only the file's sha256: its constants
are computed from the copy of that file kept in `levels/archive/` under its digest.
"""

import dataclasses
import datetime as dt
import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import Document, Workload
from iproofs.provenance import file_digest
from iproofs.schema import SchemaRegistry, load_document
from iproofs.serialize import dumps, load_yaml
from iproofs.workloads import (
    BEACON_WINDOW,
    Tokenizer,
    corpus_window_runs,
    corpus_window_v1,
    load_workload,
)

# drand chains whose round times `first_round_after` knows: chain hash -> (genesis unix time,
# period s), read from https://api.drand.sh/<hash>/info on 2026-11-10 (quicknet,
# bls-unchained-g1-rfc9380).
CHAINS = {
    "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971": (1692803367, 3),
}


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Request(Document):
    prompt_tokens: int
    output_tokens: int
    decoding: str
    ignore_eos: bool
    every_reply_token_checked: bool


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Beacon(Document):
    name: str
    chain_hash: str
    relays: tuple[str, ...]
    round: int | None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Prompts(Document):
    generator: str
    corpus_digest: str
    beacon: Beacon


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Sessions(Document):
    slots: int
    attempts_per_slot: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Baseline(Document):
    ladder: tuple[int, ...]
    plateau: float
    warmup_batches: int
    timed_batches: int
    prompts: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Order(Document):
    margin: float


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Engine(Document):
    tool: str
    repo: str
    commit: str | None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Fidelity(Document):
    test: str
    alpha: float
    exact_up_to: int
    resamples: int
    engine: Engine


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Kl(Document):
    texts: int
    tokens: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class HubSource(Document):
    hub: str
    repo: str
    revision: str | None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SourceReference(Document):
    """§7.1: the 16-bit reference from a pinned repository."""

    dtype: str
    source: HubSource


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingReference(Document):
    """§7.1: the 16-bit reference from the serving record's own files."""

    dtype: str
    serving_files: bool


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Control(Document):
    """§7.1: one honest or damaged copy, by recipe."""

    id: str
    kind: str
    recipe: str
    type: str | None = None
    every: int | None = None
    model: str | None = None
    source: HubSource | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Rung(Document):
    id: str
    model: str
    publisher: str
    parameters_total: int
    parameters_active: int
    requests_per_session: int
    workloads: Mapping[str, str]
    serving: str
    reference: SourceReference | ServingReference
    controls: tuple[Control, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Limit(Document):
    """§6.1: a check the system's own design makes impossible, in the publisher's words."""

    words: str
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class LevelSystem(Document):
    model_change: str
    limits: Mapping[str, Limit] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Level(Document):
    """`level/1`, field by field (§3.1)."""

    schema: str
    id: str
    name: str
    request: Request
    prompts: Prompts
    sessions: Sessions
    baseline: Baseline
    order: Order
    one_time_share: float  # §4.2 #8
    release: str  # its runs' release; reference/<release>.yaml holds their profiles (§4.6)
    fidelity: Fidelity
    kl: Kl
    rungs: tuple[Rung, ...]
    systems: Mapping[str, LevelSystem]

    def rung(self, rung_id: str) -> Rung:
        for r in self.rungs:
            if r.id == rung_id:
                return r
        known = ", ".join(r.id for r in self.rungs)
        raise IProofsError(ErrorKind.CONFIG, f"{self.id}: no rung {rung_id!r} (rungs: {known})")


# ---------------------------------------------------------------- files


def level_file(root: Path, level_id: str = "L1") -> Path:
    return root / "levels" / f"{level_id}.yaml"


def beacon_file(root: Path, level_id: str = "L1") -> Path:
    return root / "levels" / f"{level_id}-beacon.json"


def archive_file(root: Path, level_id: str, digest: str) -> Path:
    """`levels/archive/<id>-sha256-<hex>.yaml`: a level file as it was, named by its digest."""
    return root / "levels" / "archive" / f"{level_id}-{digest.replace(':', '-')}.yaml"


def level_digest(path: Path) -> str:
    """sha256 of the level file's bytes: recorded in a record's `level.digest`, never compared
    (§3.1)."""
    return file_digest(path)


def _registry(root: Path, registry: SchemaRegistry | None) -> SchemaRegistry:
    return registry or SchemaRegistry.from_tree(root / "schema")


def load_level(
    root: Path, level_id: str = "L1", *, registry: SchemaRegistry | None = None
) -> Level:
    """Load and validate `levels/<id>.yaml` (schema `level/1`)."""
    path = level_file(root, level_id)
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"unknown level {level_id!r}: no {path}")
    registry = _registry(root, registry)
    schema_id, tree = load_document(path, registry)
    if schema_id != "level/1":
        raise IProofsError(ErrorKind.CONFIG, f"{path}: not a level document ({schema_id})")
    level = Level.from_tree(tree)
    if level.id != level_id:
        raise IProofsError(ErrorKind.CONFIG, f"{path}: id {level.id!r} does not match the name")
    return level


# ---------------------------------------------------------------- constants (§3.1)

# The constants a record can have used, each a digest over named fields only, so a comment, a
# system's entry or a key no rule reads never changes one.
CONSTANT_GROUPS = ("request", "prompts", "baseline", "fidelity")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def _at(node: object, name: str) -> Any:
    """A field of the level model or of a level file's tree (an archived file is read as a tree,
    never as the model, whose fields follow today's schema)."""
    if isinstance(node, Mapping):
        return node.get(name)
    return getattr(node, name, None)


def _fields(node: object, names: Sequence[str]) -> dict[str, Any]:
    return {name: _plain(_at(node, name)) for name in names}


def _plain(value: object) -> object:
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    return value


def _hub(node: object) -> dict[str, Any] | None:
    return None if node is None else _fields(node, ("hub", "repo", "revision"))


def _digest(projection: Mapping[str, object]) -> str:
    return "sha256:" + hashlib.sha256(dumps(projection)).hexdigest()


def _round(root: Path, level: object) -> int:
    """The beacon round the prompts come from: the level's own, else the stored record's (a
    level file written before it named its round)."""
    beacon = _at(_at(level, "prompts"), "beacon")
    found = _at(beacon, "round")
    if found is None:
        path = beacon_file(root, str(_at(level, "id")))
        found = json.loads(path.read_text()).get("round") if path.is_file() else None
    if not isinstance(found, int):
        raise IProofsError(ErrorKind.CONFIG, f"{_at(level, 'id')}: no beacon round, so no prompts")
    return found


def constant_digests(root: Path, level: object, rung_id: str) -> dict[str, str]:
    """The digests of the constants a record of `rung_id` uses (§3.1), over the level model or a
    level file's tree: the request shape; the prompt set (§3.2: generator, corpus, beacon round,
    slots, N, window lengths, KL windows, serving prompts); the baseline ladder (§4.5); the
    fidelity reference, controls and test (§7)."""
    rung = next((r for r in _at(level, "rungs") or () if _at(r, "id") == rung_id), None)
    if rung is None:
        raise IProofsError(ErrorKind.CONFIG, f"{_at(level, 'id')}: no rung {rung_id!r}")
    request, prompts, sessions = (
        _at(level, "request"),
        _at(level, "prompts"),
        _at(level, "sessions"),
    )
    baseline, fidelity, kl = _at(level, "baseline"), _at(level, "fidelity"), _at(level, "kl")
    beacon = _at(prompts, "beacon")
    reference = _at(rung, "reference")
    controls = [
        {**_fields(c, ("id", "kind", "recipe", "type", "every", "model")),
         "source": _hub(_at(c, "source"))}
        for c in _at(rung, "controls") or ()
    ]  # fmt: skip
    projections = {
        "request": _fields(request, ("prompt_tokens", "output_tokens", "decoding", "ignore_eos",
                                     "every_reply_token_checked")),
        "prompts": {
            **_fields(prompts, ("generator", "corpus_digest")),
            "chain_hash": _at(beacon, "chain_hash"),
            "round": _round(root, level),
            "slots": _at(sessions, "slots"),
            "requests_per_session": _at(rung, "requests_per_session"),
            "prompt_tokens": _at(request, "prompt_tokens"),
            "kl_texts": _at(kl, "texts"),
            "kl_tokens": _at(kl, "tokens"),
            "serving_prompts": _at(baseline, "prompts"),
        },
        "baseline": _fields(baseline, ("ladder", "plateau", "warmup_batches", "timed_batches",
                                       "prompts")),
        "fidelity": {
            **_fields(fidelity, ("test", "alpha", "exact_up_to", "resamples")),
            "engine": _fields(_at(fidelity, "engine"), ("tool", "repo", "commit")),
            "reference": {**_fields(reference, ("dtype", "serving_files")),
                          "source": _hub(_at(reference, "source"))},
            "controls": controls,
        },
    }  # fmt: skip
    return {group: _digest(projections[group]) for group in CONSTANT_GROUPS}


def _level_tree(root: Path, level_id: str, digest: str) -> dict[str, object]:
    """The level file whose bytes have `digest`: today's `levels/<id>.yaml`, else its copy in
    `levels/archive/`, whose name must be its digest."""
    for path in (level_file(root, level_id), archive_file(root, level_id, digest)):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        got = "sha256:" + hashlib.sha256(raw).hexdigest()
        if got == digest:
            return load_yaml(path, raw)
        if path.parent.name == "archive":
            raise IProofsError(ErrorKind.INTEGRITY, f"{path}: its bytes are {got}, not its name")
    raise IProofsError(ErrorKind.CONFIG, f"{digest}: no level file with these bytes, so the "
                       "record's constants are unknown")  # fmt: skip


def record_constants(
    root: Path, level_block: Mapping[str, object], rung_id: str
) -> dict[str, str] | None:
    """The constant digests a record used: its own `constants`, or, for a record made before
    records stored them, those of the level file it names by digest (§3.1); None when the block
    names neither."""
    stored, digest = level_block.get("constants"), level_block.get("digest")
    if isinstance(stored, Mapping):
        return {str(k): str(v) for k, v in stored.items()}
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        return None
    tree = _level_tree(root, str(level_block.get("id")), digest)
    return constant_digests(root, tree, rung_id)


def constants_match(
    root: Path, level: object, rung_id: str, level_block: object, groups: Sequence[str]
) -> list[str]:
    """The groups among `groups` whose constants differ between a record's `level` block and
    the level: [] when the record counts under the level (§3.1, §11.2). A record of another
    level, or with no level block or no constants, matches none."""
    if not isinstance(level_block, Mapping) or level_block.get("id") != _at(level, "id"):
        return list(groups)
    theirs = record_constants(root, level_block, rung_id)
    if theirs is None:
        return list(groups)
    mine = constant_digests(root, level, rung_id)
    return [g for g in groups if theirs.get(g) != mine[g]]


def record_level(root: Path, level: "Level", rung_id: str) -> dict[str, object]:
    """The `level` block a record made under `level` on `rung_id` stores (`levelRef`)."""
    return {"id": level.id, "digest": level_digest(level_file(root, level.id)), "rung": rung_id,
            "constants": constant_digests(root, level, rung_id)}  # fmt: skip


# ---------------------------------------------------------------- prompts (§3.2)


def beacon_seed(randomness_hex: str) -> int:
    """The first 8 bytes, big-endian, of the round's 32-byte randomness."""
    try:
        data = bytes.fromhex(randomness_hex)
    except ValueError as e:
        raise IProofsError(ErrorKind.CONFIG, f"beacon randomness is not hex: {e}") from e
    if len(data) != 32:
        raise IProofsError(ErrorKind.CONFIG, f"beacon randomness is {len(data)} bytes, not 32")
    return int.from_bytes(data[:8], "big")


def beacon_window_v1(
    texts: list[str], tokenizer: Tokenizer, count: int, L: int, randomness_hex: str
) -> list[list[int]]:
    """Prompt generator `beacon-window/1`: `corpus-window/1` with the beacon seed."""
    return corpus_window_v1(texts, tokenizer, count, L, beacon_seed(randomness_hex))


def stream_runs(level: Level, rung: Rung) -> list[tuple[int, int]]:
    """A rung's stream as (count, window length) runs: slots·N prompts, then the KL windows,
    then the serving ladder's prompts (§4.5)."""
    prompts = level.sessions.slots * rung.requests_per_session
    return [
        (prompts, level.request.prompt_tokens),
        (level.kl.texts, level.kl.tokens),
        (level.baseline.prompts, level.request.prompt_tokens),
    ]


def rung_stream(
    texts: list[str], tokenizer: Tokenizer, level: Level, rung: Rung, randomness_hex: str
) -> list[list[int]]:
    """One stream from the beacon seed, the rung's prompts first, then its KL windows.
    Its first slots·N windows equal `beacon_window_v1` of that count."""
    runs = stream_runs(level, rung)
    return corpus_window_runs(texts, tokenizer, runs, beacon_seed(randomness_hex))


def rung_prompts(stream: Sequence[list[int]], level: Level, rung: Rung) -> list[list[int]]:
    """The rung's slots·N prompts: what the baseline serves and the fidelity reference answers."""
    count = stream_runs(level, rung)[0][0]
    if len(stream) < count:
        raise IProofsError(ErrorKind.CONFIG, f"stream of {len(stream)} has no {count} prompts")
    return list(stream[:count])


def slot_prompts(prompts: Sequence[list[int]], slot: int, n: int) -> list[list[int]]:
    """Slot k (from 1) proves prompts [(k-1)·n, k·n) of the rung's prompt set."""
    if slot < 1 or n < 1 or slot * n > len(prompts):
        raise IProofsError(
            ErrorKind.CONFIG, f"slot {slot} of {n} prompts is outside a set of {len(prompts)}"
        )
    return list(prompts[(slot - 1) * n : slot * n])


def kl_texts(stream: Sequence[list[int]], level: Level, rung: Rung) -> list[list[int]]:
    """The KL windows, after the rung's prompts in the same stream."""
    (prompts, _), (texts, _), _ = stream_runs(level, rung)
    if len(stream) < prompts + texts:
        raise IProofsError(
            ErrorKind.CONFIG, f"stream of {len(stream)} has no {prompts} + {texts} windows"
        )
    return list(stream[prompts : prompts + texts])


def baseline_prompts(stream: Sequence[list[int]], level: Level, rung: Rung) -> list[list[int]]:
    """§4.5: the serving ladder's distinct prompts, after the KL windows in the same stream."""
    (prompts, _), (texts, _), (ladder, _) = stream_runs(level, rung)
    start = prompts + texts
    if len(stream) < start + ladder:
        raise IProofsError(
            ErrorKind.CONFIG, f"stream of {len(stream)} has no {start} + {ladder} windows"
        )
    return list(stream[start : start + ladder])


# ---------------------------------------------------------------- beacon (§3.2)


def first_round_after(chain_hash: str, when: dt.datetime) -> int | None:
    """The first round of a known drand chain produced after `when`; None for an unknown
    chain. Round r is produced at genesis + (r - 1) * period."""
    if chain_hash not in CHAINS:
        return None
    genesis, period = CHAINS[chain_hash]
    return int((when.timestamp() - genesis) // period) + 2


def commit_time(root: Path, level_id: str = "L1") -> dt.datetime | None:
    """The commit time of the level file as committed, or None when git cannot say or the file
    has changes not yet committed."""
    import subprocess  # noqa: PLC0415

    rel = f"levels/{level_id}.yaml"

    def git(*args: str) -> str:
        out = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                             check=True)  # fmt: skip
        return out.stdout.strip()

    try:
        if git("rev-parse", "--is-shallow-repository") == "true":
            return None  # a shallow clone (CI) lacks the history that dates the file
        dirty = git("status", "--porcelain", "--", rel)
        stamp = git("log", "-1", "--format=%ct", "--", rel)
    except (OSError, subprocess.CalledProcessError):
        return None
    if dirty or not stamp:
        return None
    return dt.datetime.fromtimestamp(int(stamp), tz=dt.UTC)


def beacon_round(root: Path, level: Level) -> int:
    """The round the prompts come from (§3.2): the level file's own `round` if it names one,
    else the first round after the commit of the level file that fixes its constants."""
    beacon = level.prompts.beacon
    if beacon.round is not None:
        return beacon.round
    when = commit_time(root, level.id)
    if when is None:
        raise IProofsError(ErrorKind.CONFIG, f"levels/{level.id}.yaml is not committed: commit "
                           "the constants first")  # fmt: skip
    found = first_round_after(beacon.chain_hash, when)
    if found is None:
        raise IProofsError(ErrorKind.CONFIG, f"no round times known for chain {beacon.chain_hash}")
    return found


def beacon_problems(record: Mapping[str, object]) -> list[str]:
    """The checks the harness makes on one round: hex fields, and randomness = sha256 of the
    signature bytes. The BLS signature is not checked here."""
    signature, randomness = record.get("signature"), record.get("randomness")
    if not isinstance(signature, str) or not isinstance(randomness, str):
        return ["signature and randomness must be hex strings"]
    try:
        digest = hashlib.sha256(bytes.fromhex(signature)).hexdigest()
    except ValueError:
        return ["signature is not hex"]
    if digest != randomness.lower():
        return [f"randomness {randomness} is not sha256(signature) {digest}"]
    return []


def fetch_beacon(
    round_: int,
    relays: Sequence[str],
    get: Callable[[str], bytes],
    *,
    chain_hash: str,
    fetched: dt.date | None = None,
) -> dict[str, object]:
    """Fetch `/{chain_hash}/public/{round}` from every relay (at least two), require each
    answer to be that round with randomness = sha256(signature) and all answers equal; return
    the `beacon/1` record. Any failure raises; nothing is written."""
    if len(relays) < 2:
        raise IProofsError(ErrorKind.CONFIG, "the beacon is read from at least two relays")
    answers = []
    for relay in relays:
        url = f"{relay.rstrip('/')}/{chain_hash}/public/{round_}"
        try:
            answer = json.loads(get(url))
        except ValueError as e:
            raise IProofsError(ErrorKind.FETCH, f"{url}: not JSON") from e
        if not isinstance(answer, dict) or answer.get("round") != round_:
            raise IProofsError(ErrorKind.FETCH, f"{url}: the answer is not round {round_}")
        problems = beacon_problems(answer)
        if problems:
            raise IProofsError(ErrorKind.INTEGRITY, f"{url}: {problems[0]}")
        answers.append((answer["randomness"].lower(), answer["signature"].lower()))
    if len(set(answers)) != 1:
        raise IProofsError(ErrorKind.INTEGRITY, f"relays disagree on round {round_}: {relays}")
    randomness, signature = answers[0]
    return {
        "schema": "beacon/1",
        "chain_hash": chain_hash,
        "round": round_,
        "randomness": randomness,
        "signature": signature,
        "relays": list(relays),
        "fetched": (fetched or dt.datetime.now(dt.UTC).date()).isoformat(),
    }


def beacon_record_problems(record: Mapping[str, object], level: Level) -> list[str]:
    """A stored record against the level: its chain, its round once the level names one, and
    the sha256 rule."""
    beacon = level.prompts.beacon
    problems = [f"beacon record: {p}" for p in beacon_problems(record)]
    if record.get("chain_hash") != beacon.chain_hash:
        problems.append(f"beacon record chain {record.get('chain_hash')} is not the level's")
    if beacon.round is not None and record.get("round") != beacon.round:
        problems.append(f"beacon record round {record.get('round')} is not {beacon.round}")
    return problems


def load_beacon(
    root: Path, level: Level, *, registry: SchemaRegistry | None = None
) -> dict[str, object]:
    """The stored `levels/<id>-beacon.json`, validated and checked against the level."""
    path = beacon_file(root, level.id)
    if not path.is_file():
        raise IProofsError(
            ErrorKind.CONFIG, f"no {path.name}; run `iproofs level beacon` once the round is out"
        )
    schema_id, tree = load_document(path, _registry(root, registry))
    if schema_id != "beacon/1":
        raise IProofsError(ErrorKind.CONFIG, f"{path}: not a beacon record ({schema_id})")
    problems = beacon_record_problems(tree, level)
    if problems:
        raise IProofsError(ErrorKind.INTEGRITY, "\n".join(f"{path}: {p}" for p in problems))
    return tree


# ---------------------------------------------------------------- check


def _pin_problems(level: Level) -> list[str]:
    """Every value a session needs pinned: the beacon round, the fidelity engine's commit, the
    reference's and the controls' revisions (§3.2, §7.1)."""
    problems = []
    if level.prompts.beacon.round is None:
        problems.append("prompts.beacon.round is null")
    if level.fidelity.engine.commit is None:
        problems.append("fidelity.engine.commit is null")
    for i, rung in enumerate(level.rungs):
        ref = rung.reference
        if isinstance(ref, SourceReference) and ref.source.revision is None:
            problems.append(f"rungs[{i}] {rung.id}: reference.source.revision is null")
        for control in rung.controls:
            if control.source is not None and control.source.revision is None:
                problems.append(f"rungs[{i}] {rung.id}: control {control.id} revision is null")
    return problems


def _tokenizer_sha(wl: Workload) -> str | None:
    if wl.model.tokenizer_source is not None:
        return wl.model.tokenizer_source.file.sha256
    return next((f.sha256 for f in wl.model.files if f.path == wl.model.tokenizer_file), None)


def _workload_problems(wl: Workload, system: str, level: Level, rung: Rung) -> list[str]:
    where = f"rung {rung.id}, {system}: workload {wl.id}"
    pairs = [
        ("prompts.generator", wl.prompts.generator, level.prompts.generator),
        ("prompts.corpus_digest", wl.prompts.corpus_digest, level.prompts.corpus_digest),
        ("prompts.count", wl.prompts.count, rung.requests_per_session),
        ("shape.prompt_tokens", wl.shape.prompt_tokens, level.request.prompt_tokens),
        ("shape.output_tokens", wl.shape.output_tokens, level.request.output_tokens),
        ("decoding.rule", wl.decoding.rule, level.request.decoding),
    ]
    problems = [
        f"{where}: {field} {got!r} != {want!r}" for field, got, want in pairs if got != want
    ]
    if system not in wl.systems:
        problems.append(f"{where}: systems does not name {system}")
    return problems


def check_level(root: Path, level: Level, *, registry: SchemaRegistry | None = None) -> list[str]:
    """Rules the schema cannot express, across the level, its workloads, serving records,
    reference file and beacon record, and every value a session needs pinned."""
    reg = _registry(root, registry)
    problems = _pin_problems(level)
    totals = [r.parameters_total for r in level.rungs]
    if totals != sorted(totals, reverse=True) or len(set(totals)) != len(totals):
        problems.append("rungs are not in strictly decreasing parameters_total (§3.1)")
    if len({r.id for r in level.rungs}) != len(level.rungs):
        problems.append("rung ids repeat")
    b = level.baseline
    if b.prompts < (b.warmup_batches + b.timed_batches) * max(b.ladder):
        problems.append("baseline.prompts is below (warmup + timed) x the largest rung (§4.5)")
    if not (root / "reference" / f"{level.release}.yaml").is_file():
        problems.append(f"release: no reference/{level.release}.yaml holds the level's profiles")
    for rung in level.rungs:
        problems += _rung_problems(root, level, rung, reg)
    path = beacon_file(root, level.id)
    if path.is_file():  # the prompts come from the stored round (§3.2, §13)
        try:
            load_beacon(root, level, registry=reg)
        except IProofsError as e:
            problems.append(e.message)
    else:
        problems.append(f"no {path.name}: fetch the round with `iproofs level beacon`")
    return problems


def _rung_problems(root: Path, level: Level, rung: Rung, registry: SchemaRegistry) -> list[str]:
    problems = []
    if rung.parameters_active > rung.parameters_total:
        problems.append(f"rung {rung.id}: parameters_active > parameters_total")
    ids = [c.id for c in rung.controls]
    if len(set(ids)) != len(ids):
        problems.append(f"rung {rung.id}: control ids repeat")
    for kind in ("honest", "damaged"):
        if not any(c.kind == kind for c in rung.controls):
            problems.append(f"rung {rung.id}: no {kind} control (§7.3)")
    if not (root / "workloads" / "serving" / f"{rung.serving}.yaml").is_file():
        problems.append(f"rung {rung.id}: no serving record workloads/serving/{rung.serving}.yaml")
    tokenizers = set()
    for system, workload_id in sorted(rung.workloads.items()):
        if system not in level.systems:
            problems.append(f"rung {rung.id}: system {system} has no entry under systems")
        try:
            wl = load_workload(workload_id, root=root, registry=registry)
        except IProofsError as e:
            problems.append(f"rung {rung.id}, {system}: {e.message}")
            continue
        problems += _workload_problems(wl, system, level, rung)
        tokenizers.add(_tokenizer_sha(wl))
    if len(tokenizers) > 1:
        problems.append(f"rung {rung.id}: its workloads name different tokenizer files")
    return problems


def rung_tokenizer_workload(root: Path, level: Level, rung: Rung) -> Workload:
    """The workload whose tokenizer encodes the rung's stream (the first by system id; the
    check requires every workload of a rung to share one tokenizer file)."""
    if not rung.workloads:
        raise IProofsError(ErrorKind.CONFIG, f"rung {rung.id} names no workload, so no tokenizer")
    system = sorted(rung.workloads)[0]
    workload = load_workload(rung.workloads[system], root=root, registry=_registry(root, None))
    if workload.prompts.generator != BEACON_WINDOW:
        raise IProofsError(ErrorKind.CONFIG, f"{workload.id}: generator is not {BEACON_WINDOW}")
    return workload
