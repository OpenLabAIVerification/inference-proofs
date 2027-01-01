"""Workload resolution, model fetch and prompt materialisation (STANDARD.md §3)."""

import dataclasses
import functools
import hashlib
import json
import math
import os
import random
import shutil
import stat
import time
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Protocol

from iproofs import gguf
from iproofs.derive import QuantityTree
from iproofs.errors import ErrorKind, IProofsError
from iproofs.gguf import ActiveWeights
from iproofs.model import Corpus, ModelFile, Workload, load
from iproofs.provenance import (
    checked_tree_digest,
    corpus_digest,
    file_digest,
    hex_digests,
    model_digest,
    prompt_set_digest,
)
from iproofs.quantity import Grade, NullReason, SourceKind, Unit
from iproofs.schema import SchemaRegistry
from iproofs.serialize import write_jsonl


def workload_file(root: Path, workload_id: str) -> Path:
    return root / "workloads" / f"{workload_id}.yaml"


def workload_digest(root: Path, workload_id: str) -> str:
    """File digest of the workload YAML, recorded in the manifest (§11.1)."""
    return file_digest(workload_file(root, workload_id))


def check_workload(wl: Workload, root: Path) -> list[str]:
    """Cross-field and cross-file rules the schema cannot express (§3.1)."""
    problems = []
    shape = wl.shape
    if wl.prompts.count != shape.batch_size * shape.batches_per_session:
        problems.append(
            f"INV-WL-4: prompts.count {wl.prompts.count} != shape.batch_size {shape.batch_size}"
            f" * shape.batches_per_session {shape.batches_per_session}"
        )
    if wl.prompts.length_rule.prompt_tokens != shape.prompt_tokens:
        problems.append(
            f"INV-WL-4: prompts.length_rule.prompt_tokens {wl.prompts.length_rule.prompt_tokens}"
            f" != shape.prompt_tokens {shape.prompt_tokens}"
        )
    start = int(any(declares_start_token(root, s, wl.id) for s in wl.systems))  # §3.2
    needed = shape.prompt_tokens + start + shape.output_tokens - 1
    if shape.context_window < needed:
        named = " + 1 (a start token)" if start else ""
        problems.append(
            f"shape.context_window {shape.context_window} < prompt_tokens{named} + output_tokens"
            f" - 1 = {needed}"
        )
    source = wl.model.tokenizer_source
    if source is not None and wl.model.tokenizer_file != source.file.path:
        problems.append(
            f"model.tokenizer_file {wl.model.tokenizer_file!r} is not"
            f" model.tokenizer_source.file.path {source.file.path!r}"
        )
    elif source is None and wl.model.tokenizer_file not in {f.path for f in wl.model.files}:
        problems.append(f"model.tokenizer_file {wl.model.tokenizer_file!r} is not in model.files")
    problems += _weight_bits_problems(wl)
    for system in wl.systems:
        if not (root / "systems" / system / "system.yaml").is_file():
            problems.append(f"systems: {system!r} has no systems/{system}/system.yaml")
    serving = [s for s in wl.systems if reference_role(root, s) == "serve"]
    if len(serving) > 1:
        problems.append(
            f"SRV-7: systems names {len(serving)} production-serving systems {serving}; a workload"
            " names at most one with reference_role serve (§4.5)"
        )
    return problems


def declares_start_token(root: Path, system: str, workload: str) -> bool:
    """Whether the system's system.yaml declares a start token its prompts are proved with
    (§3.2) and lists `workload` among those it runs at its pin, read as written; False without a
    system.yaml. A workload the system ran at an earlier pin keeps the shape its records ran."""
    import yaml  # noqa: PLC0415

    path = root / "systems" / system / "system.yaml"
    doc = yaml.safe_load(path.read_text()) if path.is_file() else None
    if not isinstance(doc, dict) or doc.get("start_token") is None:
        return False
    return workload in (doc.get("workloads") or [])


def reference_role(root: Path, system: str) -> str | None:
    """`reference_role` (serve, recompute) of a reference system's system.yaml (§4.5), read
    as written; None for a proving or test system, or a system without a system.yaml."""
    import yaml  # noqa: PLC0415

    path = root / "systems" / system / "system.yaml"
    doc = yaml.safe_load(path.read_text()) if path.is_file() else None
    if not isinstance(doc, dict) or doc.get("kind") != "reference":
        return None
    role = doc.get("reference_role")
    return str(role) if role else None


def file_size_bits(wl: Workload, files: Sequence[str]) -> float:
    """§4.2 #20: bytes of the listed weight files x 8 / `model.parameters.total`."""
    sizes = {f.path: f.bytes for f in wl.model.files}
    return sum(sizes[path] for path in files) * 8 / wl.model.parameters.total


def weight_bits(wl: Workload) -> float | None:
    """The workload's weight bits (§4.2 #20): typed for a `stated` basis, computed from the listed
    files for `file_size`, typed for `computed` (the files are not in the tree, so fetch-model and
    CI recompute the typed value), None when the record has none."""
    wb = wl.precision.weight_bits
    if wb is None:
        return None
    if wb.basis == "file_size" and wb.files is not None:
        return file_size_bits(wl, wb.files)
    return wb.bits


def _weight_bits_problems(wl: Workload) -> list[str]:
    """§4.2 #20: a `file_size` or `computed` basis lists weight files of `model.files`."""
    wb = wl.precision.weight_bits
    if wb is None or wb.files is None:
        return []
    listed = {f.path for f in wl.model.files}
    unknown = [path for path in wb.files if path not in listed]
    return [f"precision.weight_bits.files {unknown} are not in model.files"] if unknown else []


def stated_tolerance(count: int) -> Fraction:
    """§4.2 #20: half a unit of the last non-zero digit of a stated count, the precision
    the count is stated to: 17,000,000,000 ("17B") gives 500,000,000; an exact count gives 1/2."""
    unit = 1
    while count and count % (unit * 10) == 0:
        unit *= 10
    return Fraction(unit, 2)


def check_computed_bits(wl: Workload, result: ActiveWeights) -> list[str]:
    """§4.2 #20: the record's `bits` equal the method's result in binary64, and the active
    and total weights the method counts reproduce `model.parameters.active_per_token` and
    `model.parameters.total` within `stated_tolerance`, which checks the method against the
    model's own documentation."""
    wb = wl.precision.weight_bits
    if wb is None or wb.basis != "computed":
        return [f"{wl.id}: precision.weight_bits has no computed basis"]
    problems = []
    if wb.bits != result.bits:
        problems.append(
            f"{wl.id}: precision.weight_bits.bits {wb.bits!r} != {result.bits!r} computed by"
            f" {wb.method} from the files"
        )
    params = wl.model.parameters
    counts: list[tuple[str, Fraction, str, int]] = [
        ("active", result.active_weights, "active_per_token", params.active_per_token),
        ("total", Fraction(result.total_weights), "total", params.total),
    ]
    for label, counted, field, stated in counts:
        if abs(counted - stated) > stated_tolerance(stated):
            problems.append(
                f"{wl.id}: {wb.method} counts {float(counted):.0f} {label} weights,"
                f" outside {stated} +/- {float(stated_tolerance(stated)):g}"
                f" (model.parameters.{field})"
            )
    return problems


def _gguf_files(wl: Workload) -> list[ModelFile]:
    wb = wl.precision.weight_bits
    if wb is None or wb.basis != "computed" or wb.files is None:
        raise IProofsError(ErrorKind.CONFIG, f"{wl.id}: precision.weight_bits is not computed")
    if wb.method != gguf.METHOD:
        raise IProofsError(ErrorKind.CONFIG, f"{wl.id}: unknown weight-bits method {wb.method}")
    sizes = {f.path: f for f in wl.model.files}
    return [sizes[path] for path in wb.files]


def computed_bits(wl: Workload, sources: Callable[[ModelFile], gguf.ByteSource]) -> ActiveWeights:
    """Rerun the record's `computed` method over the headers of its listed files and check the
    result (`check_computed_bits`); a difference is a `config` error. `sources` gives the bytes
    of one listed file: the verified local copy, or range reads on the pinned revision."""
    headers = [gguf.read_header(sources(f), f.bytes) for f in _gguf_files(wl)]
    result = gguf.active_mean_bits(headers)
    problems = check_computed_bits(wl, result)
    if problems:
        raise IProofsError(ErrorKind.CONFIG, "\n".join(problems))
    return result


def hub_sources(wl: Workload) -> Callable[[ModelFile], gguf.ByteSource]:
    """Range reads of the listed files at the pinned revision: headers only, no weights."""
    return lambda f: gguf.http_source(
        gguf.hub_url(wl.model.source.repo, wl.model.revision, f.path), f.bytes
    )


def local_sources(directory: Path) -> Callable[[ModelFile], gguf.ByteSource]:
    return lambda f: gguf.file_source(inside(directory, f.path))


def inside(base: Path, rel: str) -> Path:
    """`base / rel` for a path a record lists. A path written to leave `base` (absolute or
    with `..`) is a `config` error; one that leaves it through a link on disk is `integrity`."""
    path = base / rel
    if Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise IProofsError(ErrorKind.CONFIG, f"{rel!r} is not a path inside {base}")
    if not path.resolve().is_relative_to(base.resolve()):
        raise IProofsError(ErrorKind.INTEGRITY, f"{path} leads out of {base}")
    return path


def asserted_inputs(wl: Workload) -> dict[str, QuantityTree]:
    """The workload record's inputs to D-APT-S and D-SPAB-S as `asserted` quantities,
    which the runner copies into run.json `inputs` (§4.2 #20): a later correction of the
    workload file cannot change a stored run's inputs. No weight bits: null `missing_input`."""
    ref = f"workloads/{wl.id}.yaml#"
    bits = weight_bits(wl)

    def asserted(value: float | None, unit: Unit, pointer: str) -> QuantityTree:
        return {
            "value": value,
            "unit": str(unit),
            "scope": None,
            "grade": str(Grade.ASSERTED),
            "source": {"kind": str(SourceKind.REFERENCE_FILE), "ref": ref + pointer},
            "null_reason": None if value is not None else str(NullReason.MISSING_INPUT),
        }

    return {
        "active_parameters_per_token": asserted(
            wl.model.parameters.active_per_token, Unit.COUNT, "/model/parameters/active_per_token"
        ),
        "weight_bits": asserted(bits, Unit.BIT_PER_WEIGHT, "/precision/weight_bits"),
    }


def load_workload(
    workload_id: str,
    version: int | None = None,
    *,
    root: Path,
    registry: SchemaRegistry,
) -> Workload:
    """Load and validate `workloads/<id>.yaml`, then check the loader rules (config errors)."""
    path = workload_file(root, workload_id)
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"unknown workload {workload_id!r}: no {path}")
    wl = load(path, registry)
    if not isinstance(wl, Workload):
        raise IProofsError(ErrorKind.CONFIG, f"{path}: not a workload document")
    problems = []
    if wl.id != workload_id:
        problems.append(f"id {wl.id!r} does not match the file name")
    if version is not None and wl.version != version:
        problems.append(f"version {wl.version} != requested version {version}")
    problems += check_workload(wl, root)
    if problems:
        raise IProofsError(ErrorKind.CONFIG, "\n".join(f"{path}: {p}" for p in problems))
    wb = wl.precision.weight_bits
    if wb is not None and wb.bits is None:  # §4.2 #20: the loader computes a file_size width
        computed = dataclasses.replace(wb, bits=weight_bits(wl))
        wl = dataclasses.replace(
            wl, precision=dataclasses.replace(wl.precision, weight_bits=computed)
        )
    return wl


class Encoding(Protocol):
    @property
    def ids(self) -> Sequence[int]: ...


class Tokenizer(Protocol):
    """The part of a `tokenizers.Tokenizer` the generator uses."""

    def encode(self, sequence: str, *, add_special_tokens: bool) -> Encoding: ...


def load_tokenizer(path: Path) -> Tokenizer:
    """Load a model's tokenizer file; the optional `tokenizers` package is imported lazily."""
    try:
        import tokenizers  # noqa: PLC0415 (optional extra, INV-ARCH-6)
    except ImportError as e:
        raise IProofsError(
            ErrorKind.ENVIRONMENT, "tokenizers is not installed; install the [prompts] extra"
        ) from e
    tokenizer: Tokenizer = tokenizers.Tokenizer.from_file(str(path))
    return tokenizer


def corpus_window_v1(
    texts: list[str],
    tokenizer: Tokenizer,
    count: int,
    L: int,
    seed: int,
) -> list[list[int]]:
    """Prompt generator `corpus-window/1` (§3). Any change is `corpus-window/2`.

    Only `random.Random(seed).random()` is called: CPython guarantees that sequence
    across versions, not `randrange`, `choice` or `shuffle` (INV-WL-2).
    """
    return corpus_window_runs(texts, tokenizer, [(count, L)], seed)


def corpus_window_runs(
    texts: list[str],
    tokenizer: Tokenizer,
    runs: Sequence[tuple[int, int]],
    seed: int,
) -> list[list[int]]:
    """`corpus-window/1` drawn as one stream in runs of (count, L): one generator, one
    `random()` per window, each run's windows `L` tokens long. One run is `corpus_window_v1`;
    §3.2 draws a rung's prompts, then its KL windows, from one stream."""
    ids = list(tokenizer.encode("\n".join(texts), add_special_tokens=False).ids)
    n = len(ids)
    for _, L in runs:
        if n < L:
            raise IProofsError(
                ErrorKind.CONFIG, f"corpus shorter than prompt length: {n} tokens < {L}"
            )
    rng = random.Random(seed)
    prompts = []
    for count, L in runs:
        for _ in range(count):
            offset = math.floor(rng.random() * (n - L + 1))
            prompts.append(ids[offset : offset + L])
    return prompts


def write_prompt_set(path: Path, prompts: list[list[int]]) -> str:
    """Write `prompts.jsonl`, one JSON array of token ids per line; return its digest."""
    write_jsonl(path, prompts)
    return prompt_set_digest(path)


# ---------------------------------------------------------------- resolution for a job

# Local corpora known by digest. The CI corpus is the fixture corpus; the real corpus is
# fetched into the cache by `iproofs prompts build` (issue #133).
LOCAL_CORPORA = ("harness/tests/fixtures/prompts",)


@dataclass(frozen=True, slots=True)
class _Encoding:
    ids: Sequence[int]


class VocabTokenizer:
    """The toy character vocabulary format `{"vocab": {char: id}}` used by the fake system."""

    def __init__(self, path: Path) -> None:
        self.vocab: dict[str, int] = json.loads(path.read_text())["vocab"]

    def encode(self, sequence: str, *, add_special_tokens: bool) -> Encoding:
        missing = sorted({c for c in sequence if c not in self.vocab})
        if missing:
            raise IProofsError(
                ErrorKind.CONFIG, f"characters outside the toy vocabulary: {missing}"
            )
        return _Encoding([self.vocab[c] for c in sequence])


def tokenizer_for(path: Path) -> Tokenizer:
    """A model's tokenizer file: the toy vocabulary format, else a `tokenizers` file."""
    head = json.loads(path.read_text())
    if isinstance(head, dict) and "vocab" in head and "model" not in head:
        return VocabTokenizer(path)
    return load_tokenizer(path)


def local_corpus(root: Path, digest: str) -> list[str] | None:
    """Corpus texts in id order for a corpus digest, if a local copy has that digest."""
    for rel in LOCAL_CORPORA:
        files = {p.stem: p for p in sorted((root / rel).glob("*.txt"))}
        if files and corpus_digest(files) == digest:
            return [files[k].read_text("utf-8") for k in sorted(files, key=str.encode)]
    return None


def model_dir(root: Path, wl: Workload) -> Path:
    """The weights directory of a workload, hash-checked before any container sees it."""
    if wl.model.source.hub != "repository" or wl.model.source.path is None:
        raise IProofsError(
            ErrorKind.CONFIG,
            f"{wl.id}: weights not fetched; run `iproofs fetch-model {wl.id}` (issue #132)",
        )
    path = inside(root, wl.model.source.path)
    if model_digest(path) != wl.model.digest:
        raise IProofsError(
            ErrorKind.INTEGRITY, f"{wl.id}: model digest of {path.name} does not match the workload"
        )
    return path


CORPUS_WINDOW = "corpus-window/1"
BEACON_WINDOW = "beacon-window/1"


def generator_seed(wl: Workload, seed: int | Mapping[str, object]) -> int:
    """The integer seed of the workload's generator: `corpus-window/1` takes a seed;
    `beacon-window/1` takes the level's beacon record (`beacon/1`), whose randomness gives the
    seed (§3.2). A mismatch is a `config` error, so a beacon workload never runs on a
    drawn seed."""
    if wl.prompts.generator == BEACON_WINDOW:
        if not isinstance(seed, Mapping) or not isinstance(seed.get("randomness"), str):
            raise IProofsError(
                ErrorKind.CONFIG, f"{wl.id}: {BEACON_WINDOW} takes the level's beacon record"
            )
        from iproofs.level import beacon_seed  # noqa: PLC0415 (iproofs.level imports this module)

        return beacon_seed(str(seed["randomness"]))
    if isinstance(seed, Mapping):
        raise IProofsError(ErrorKind.CONFIG, f"{wl.id}: {wl.prompts.generator} takes a seed")
    return seed


def materialise_prompts(
    root: Path,
    wl: Workload,
    models: Path,
    seed: int | Mapping[str, object],
    *,
    count: int | None = None,
    own_tokenizer: bool = False,
    slot: int | None = None,
) -> list[list[int]]:
    """The job's prompt set: corpus-window/1 over the workload's corpus with its tokenizer.
    `seed` is the job's seed, or for `beacon-window/1` the level's beacon record
    (`generator_seed`). `count` draws more prompts from the same seeded generator, so the first
    `prompts.count` are the workload's set (§3.2); `slot` k (§2, from 1)
    gives prompts [(k-1)·count, k·count) of the stream instead; `own_tokenizer` reads the
    workload's tokenizer file alone, for a job whose model directory holds other files
    (production serving)."""
    seed = generator_seed(wl, seed)
    if slot is not None and (slot < 1 or count is not None):
        raise IProofsError(ErrorKind.CONFIG, f"slot {slot}: slots start at 1 and take no count")
    texts = local_corpus(root, wl.prompts.corpus_digest) or pinned_corpus(
        root, wl.prompts.corpus_digest
    )
    if texts is None:
        raise IProofsError(
            ErrorKind.CONFIG, f"{wl.id}: corpus {wl.prompts.corpus_digest} is not available locally"
        )
    path = models / wl.model.tokenizer_file
    if wl.model.tokenizer_source is not None or own_tokenizer:  # not in the weights directory
        path = tokenizer_file(root, wl, default_cache())
    tokenizer = tokenizer_for(path)
    n, length = wl.prompts.count, wl.prompts.length_rule.prompt_tokens
    if slot is not None:
        return corpus_window_v1(texts, tokenizer, slot * n, length, seed)[(slot - 1) * n :]
    return corpus_window_v1(texts, tokenizer, count or n, length, seed)


# ---------------------------------------------------------------- model fetch (§11.1)

Download = Callable[[str, str, list[str], Path, str | None], None]


def default_cache() -> Path:
    return Path(os.environ.get("IPROOFS_CACHE", Path.home() / ".cache/iproofs"))


def hub_download(repo: str, revision: str, files: list[str], into: Path, token: str | None) -> None:
    """`huggingface_hub.snapshot_download` of exactly `files` (the `[fetch]` extra, lazy)."""
    try:
        from huggingface_hub import snapshot_download  # noqa: PLC0415 (INV-ARCH-6)
    except ImportError as e:
        raise IProofsError(
            ErrorKind.CONFIG, "fetching weights needs the [fetch] extra (huggingface_hub)"
        ) from e
    try:
        snapshot_download(
            repo_id=repo, revision=revision, allow_patterns=files, local_dir=into, token=token
        )
    except Exception as e:
        raise IProofsError(ErrorKind.FETCH, f"download of {repo}@{revision} failed: {e}") from e


def _check_files(wl: Workload, directory: Path) -> None:
    """§11.1: the exact file set, every digest, then the model digest."""
    want = {f.path: f.sha256 for f in wl.model.files}
    have = {
        p.relative_to(directory).as_posix(): p
        for p in directory.rglob("*")
        if p.is_file() and ".cache" not in p.relative_to(directory).parts
    }
    missing, extra = sorted(set(want) - set(have)), sorted(set(have) - set(want))
    if missing or extra:
        raise IProofsError(
            ErrorKind.INTEGRITY, f"{wl.id}: model files missing {missing}, unexpected {extra}"
        )
    hexes = hex_digests(have)  # every file read once; the model digest is over these
    for name, digest in want.items():
        if hexes[name] != digest.removeprefix("sha256:"):
            raise IProofsError(ErrorKind.INTEGRITY, f"{wl.id}: {name} does not match its digest")
    if checked_tree_digest(directory, hexes) != wl.model.digest:
        raise IProofsError(ErrorKind.INTEGRITY, f"{wl.id}: model digest does not match")


def ensure_model(
    wl: Workload,
    cache: Path,
    *,
    download: Download | None = None,
    retry: Callable[[Callable[[], None]], None] = lambda op: op(),
    token: str | None = None,
) -> Path:
    """Return a read-only directory whose file set and digests equal `wl.model`.

    Absent: download the exact file list into a temporary sibling (`retry` wraps the call),
    check it, rename it into place and drop write permission. Present: rehash it;
    a mismatch moves the entry to `quarantine/` and fails with `integrity`, never refetching.
    `token` is `HF_TOKEN`, passed to `download` and nowhere else. A `computed` weight width is
    then recomputed from the verified files (§4.2 #20); a difference is `config`."""
    target = cache / "models" / wl.model.digest.removeprefix("sha256:")
    if target.is_dir():
        try:
            _check_files(wl, target)
        except IProofsError:
            quarantine = cache / "quarantine" / f"{target.name}-{os.getpid()}"
            quarantine.parent.mkdir(parents=True, exist_ok=True)
            _writable(target)
            target.rename(quarantine)
            raise
        _recheck_bits(wl, target)
        return target
    tmp = target.with_name(f".tmp-{target.name}-{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        files = [f.path for f in wl.model.files]
        fetch = download or hub_download
        retry(lambda: fetch(wl.model.source.repo, wl.model.revision, files, tmp, token))
        shutil.rmtree(tmp / ".cache", ignore_errors=True)  # the hub client's bookkeeping
        _check_files(wl, tmp)
        try:
            tmp.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            shutil.rmtree(tmp, ignore_errors=True)  # another process put it in place first
            return ensure_model(wl, cache, download=download, retry=retry, token=token)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    for p in [*target.rglob("*"), target]:
        p.chmod(p.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    _recheck_bits(wl, target)
    return target


def _recheck_bits(wl: Workload, directory: Path) -> None:
    wb = wl.precision.weight_bits
    if wb is not None and wb.basis == "computed":
        computed_bits(wl, local_sources(directory))


def _writable(directory: Path) -> None:
    for p in [directory, *directory.rglob("*")]:
        p.chmod(p.stat().st_mode | stat.S_IWUSR)


# ---------------------------------------------------------------- corpus fetch (§11.1)

CORPUS_FILE = "workloads/prompts/corpus.yaml"
CORPUS_TEXTS = "workloads/prompts/texts"  # the repository's copy of each text, <id>.txt


def http_get(url: str, timeout_s: float = 60.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "iproofs-corpus-fetch"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            data: bytes = response.read()
            return data
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise IProofsError(ErrorKind.FETCH, f"download of {url} failed: {e}") from e


def ensure_corpus(
    corpus: Corpus,
    cache: Path,
    *,
    texts: Path | None = None,
    get: Callable[[str], bytes] | None = None,
    retry: Callable[[Callable[[], bytes]], bytes] = lambda op: op(),
) -> dict[str, Path]:
    """§3.2: each text in `$IPROOFS_CACHE/corpus/<sha256 hex>`, copied once from `texts/<id>.txt`,
    or downloaded once where that folder has no copy, and checked every time; a mismatch is
    `integrity`. Returns id -> verified file."""
    fetch = get or http_get
    out: dict[str, Path] = {}
    for text in corpus.texts:
        path = cache / "corpus" / text.sha256
        if not path.is_file():
            kept = None if texts is None else texts / f"{text.id}.txt"
            if kept is not None and kept.is_file():
                data, source = kept.read_bytes(), str(kept)
            else:
                data, source = retry(functools.partial(fetch, text.source_url)), text.source_url
            if hashlib.sha256(data).hexdigest() != text.sha256:
                raise IProofsError(
                    ErrorKind.INTEGRITY, f"{text.id}: {source} does not match its sha256"
                )
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".tmp-{path.name}-{os.getpid()}")
            tmp.write_bytes(data)
            tmp.rename(path)
        elif file_digest(path) != f"sha256:{text.sha256}":
            raise IProofsError(ErrorKind.INTEGRITY, f"{text.id}: cached corpus file changed")
        out[text.id] = path
    return out


CORPUS_FETCH_WAITS_S = (2.0, 8.0)  # three attempts


def _corpus_retry(op: Callable[[], bytes]) -> bytes:
    for wait in CORPUS_FETCH_WAITS_S:
        try:
            return op()
        except IProofsError as e:
            if e.kind is not ErrorKind.FETCH:
                raise
            time.sleep(wait)
    return op()


def fetch_corpus(root: Path, *, cache: Path | None = None) -> dict[str, Path]:
    """Every text of `workloads/prompts/corpus.yaml` in the verified cache, copied or fetched if
    absent: what a hosted job runs before it fetches any weights."""
    corpus = load(root / CORPUS_FILE, SchemaRegistry.from_tree(root / "schema"))
    assert isinstance(corpus, Corpus)
    return ensure_corpus(
        corpus, cache or default_cache(), texts=root / CORPUS_TEXTS, retry=_corpus_retry
    )


def normalised(data: bytes) -> str:
    """§3 normalisation: strip a BOM, LF newlines, Unicode NFC."""
    text = data.decode("utf-8").removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", text)


def pinned_corpus(
    root: Path, digest: str, *, cache: Path | None = None, get: Callable[[str], bytes] | None = None
) -> list[str] | None:
    """The texts of `workloads/prompts/corpus.yaml` when its digest is `digest`, read only
    from the verified cache, in id order (§3)."""
    path = root / CORPUS_FILE
    if not path.is_file():
        return None
    corpus = load(path, SchemaRegistry.from_tree(root / "schema"))
    assert isinstance(corpus, Corpus)
    if listed_digest(corpus) != digest:
        return None  # another corpus: nothing to fetch
    files = ensure_corpus(corpus, cache or default_cache(), texts=root / CORPUS_TEXTS, get=get,
                          retry=_corpus_retry if get is None else lambda op: op())  # fmt: skip
    return [normalised(files[k].read_bytes()) for k in sorted(files, key=str.encode)]


def listed_digest(corpus: Corpus) -> str:
    """§3: sha256 over `<id>\t<sha256>\n` sorted by id bytes, from the listing alone; it
    equals `corpus_digest` of the verified files."""
    lines = sorted((f"{t.id}\t{t.sha256}\n" for t in corpus.texts), key=str.encode)
    return "sha256:" + hashlib.sha256("".join(lines).encode()).hexdigest()


def tokenizer_file(
    root: Path, wl: Workload, cache: Path, *, download: Download | None = None
) -> Path:
    """The workload's tokenizer file, verified: from the toy model in this repository, from a
    verified model cache entry, or fetched alone and checked against its listed sha256 (so
    checking a prompt set needs no weights)."""
    name, source = wl.model.tokenizer_file, wl.model.tokenizer_source
    repo, revision = wl.model.source.repo, wl.model.revision
    if source is not None:  # a second pinned repository: never inside the weights directory
        listed: ModelFile | None = source.file
        repo, revision = source.repo, source.revision
    elif wl.model.source.hub == "repository":
        return inside(model_dir(root, wl), name)
    else:
        listed = next((f for f in wl.model.files if f.path == name), None)
        model = inside(cache / "models" / wl.model.digest.removeprefix("sha256:"), name)
        if listed is not None and (model.is_file() or model.is_symlink()):
            if model.is_symlink() or not _matches(model, listed):  # hashed before use
                raise IProofsError(ErrorKind.INTEGRITY, f"{wl.id}: cached {name} changed")
            return model
    if listed is None:
        raise IProofsError(ErrorKind.CONFIG, f"{wl.id}: {name} is not in model.files")
    path = inside(cache / "tokenizers" / listed.sha256.removeprefix("sha256:"), name)
    if not path.is_file() and not path.is_symlink():
        tmp = path.parent.with_name(f".tmp-{path.parent.name}-{os.getpid()}")
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            (download or hub_download)(repo, revision, [name], tmp, None)
            got = inside(tmp, name)
            if not _matches(got, listed):
                raise IProofsError(
                    ErrorKind.INTEGRITY, f"{wl.id}: {name} does not match its sha256"
                )
            path.parent.mkdir(parents=True, exist_ok=True)
            got.rename(path)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    elif path.is_symlink() or not _matches(path, listed):
        raise IProofsError(ErrorKind.INTEGRITY, f"{wl.id}: cached {name} changed")
    return path


def _matches(path: Path, listed: ModelFile) -> bool:
    return file_digest(path).removeprefix("sha256:") == listed.sha256.removeprefix("sha256:")


def tokenizers_version() -> str | None:
    """The `tokenizers` library version: a different version can tokenize differently, which
    shows as a different prompt-set digest (§3)."""
    try:
        import tokenizers  # noqa: PLC0415 (optional extra, INV-ARCH-6)
    except ImportError:
        return None
    return str(tokenizers.__version__)
