"""`iproofs top-token run` and `iproofs top-token report` (STANDARD.md §7.4).

`run` drives a reference image (`ref-fidelity`, `ref-fidelity-cpu` or `ref-fidelity-vllm`)
through the container runners of `iproofs.adapter`: one `info` call, then one `prove` call
with `"call": "top-token"` that converts the reference and gives its top token at every reply
position of each request it is sent. The requests are the replies of the sets asked for, the
rung's controls (§7.1), its rows (the accepted replies of each row's counted sessions, §5.1,
§7.2; a prompt whose reply was not accepted is not sent) and,
when named, the reference's own replies, keyed by `iproofs.top_token.score_key` (a row whose
counted sessions proved their prompts after a start token, §3.2, is sent and keyed with it before
the prompt): a key stored
before is never sent again, and identical replies to one prompt are sent once (§7.4). It stores
under `results/<release>/top-token/<rung>/` the lines the image finished (`scores-<name>.jsonl`),
the logs, and its record (`run-<name>.json`, schema `top-token-run/1`), including on the job's
deadline (SIGTERM), so no finished line is lost (§10.5). `--limit N` sends the first N keys
only; its scores count. `--rate-load-s` and `--rate-unit-s` give the rung job's rate check
(§10, `iproofs.rate_check`): the call's saves are watched as they come, and a call slower than
2 times the estimate is stopped, its finished lines kept. `--tree DIR` reads the
replies and the earlier runs from a copy of the checkout (preview/build.py's, which places
development sessions as rows); the code, the pins and the recorded git state stay the
checkout's.

`report` reads the stored scores at the reference identity of the rung's newest run (§7.4:
one identity per rung) and prints, as JSON, the rung's block as the board carries it: each row's
figure, each control's and the reference's own, or why one has none.
"""

import argparse
import contextlib
import json
import os
import shutil
import signal
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from iproofs.commands import Command
from iproofs.commands import fidelity as fid
from iproofs.errors import ErrorKind, IProofsError

if TYPE_CHECKING:
    from iproofs.level import Level, Rung
    from iproofs.rate_check import RateCheck, Save
    from iproofs.schema import SchemaRegistry
    from iproofs.top_token import Replies

REQUESTS = "top-token-requests.jsonl"  # in the job's io directory, outside io/top-token
SCORES_CAP = 256 << 20  # bytes of scores.jsonl read back from the image
RATE_POLL_S = 0.25  # how often the rate check reads the call's saves
RATE_SIGNAL = signal.SIGUSR1  # the rate check's stop, sent to the main thread


def register(sub: "argparse._SubParsersAction[argparse.ArgumentParser]", command: Command) -> None:
    """Add this module's subcommands to the top-level parser."""
    from iproofs.cli import gpu_list  # noqa: PLC0415 (iproofs.cli is loaded: it calls this)

    parent = sub.add_parser("top-token", help="top-token agreement of a rung (STANDARD.md §7.4)")
    tsub = parent.add_subparsers(dest="top_token_command", required=True, metavar="ACTION")
    p = command("run", "the reference's top token at each position of the rung's replies",
                tsub, "top-token run")  # fmt: skip
    p.add_argument("--level", default="L1", help="level id (default: L1)")
    p.add_argument("--rung", required=True)
    p.add_argument("--release", required=True)
    p.add_argument(
        "--prompts-dir",
        type=Path,
        required=True,
        help="the directory `iproofs level prompts RUNG --out DIR` wrote (prompts.jsonl)",
    )
    p.add_argument(
        "--engine",
        choices=sorted(fid.SYSTEMS),
        required=True,
        help="the reference engine of the rung (§7.1): llama.cpp (the CUDA build), llama.cpp-cpu "
        "(the same pin built for CPUs) or vllm",
    )
    p.add_argument(
        "--reference-dir",
        type=Path,
        help="the rung's 16-bit release, for a rung whose reference is not its serving record",
    )
    p.add_argument(
        "--sets",
        metavar="ID[,ID]",
        help="the sets to score: control ids, row systems, `reference` (the reference's own "
        "replies); default: every control and row with replies",
    )
    p.add_argument("--limit", type=int, help="the first N keys only")
    p.add_argument(
        "--rate-load-s",
        type=float,
        help="the rate check (§10): the seconds before the first reply is scored (the load), "
        "the rung job's rate_check.load_s; with --rate-unit-s",
    )
    p.add_argument(
        "--rate-unit-s",
        type=float,
        help="the rate check (§10): the seconds of each scored reply, rate_check.unit_s",
    )
    p.add_argument("--slots", type=int, default=1, help="llama-server slots (default: 1)")
    p.add_argument(
        "--gpus",
        type=gpu_list,
        default=[],
        metavar="LIST",
        help="the GPUs the engine call gets (default: none, a CPU run)",
    )
    p.add_argument(
        "--cpuset",
        metavar="LIST",
        help="the CPUs the calls get (default: those this process may run on)",
    )
    p.add_argument(
        "--timeout-h",
        type=float,
        required=True,
        help="each call's limit, the rung job's call_limit_s (STANDARD.md §10.2)",
    )
    p.add_argument(
        "--work",
        type=Path,
        help="the job's io directory (default: fidelity-work/<release>/<rung>/top-token)",
    )
    p.add_argument(
        "--tree",
        type=Path,
        help="a copy of this checkout whose results/ hold the rung's fidelity run, its rows and "
        "earlier top-token runs (preview/build.py's OUT/tree); the code, pins and git state are "
        "this checkout's (default: this checkout)",
    )
    p.add_argument(
        "--results", type=Path, help="where the run is stored (default: the tree's results/)"
    )
    p.add_argument("--name", help="the run's name (default: <engine>-<k>, the next free k)")
    p.add_argument("--hosted", action="store_true", help="this container is the pinned image")
    p.add_argument("--image", metavar="IMAGE_ID", help="a locally built image by ID")
    p.add_argument("--in-process", action="store_true", help=argparse.SUPPRESS)  # tests only
    p.set_defaults(handler=run)

    p = command("report", "each set's figure, as JSON (CPU)", tsub,
                "top-token report")  # fmt: skip
    p.add_argument("--level", default="L1", help="level id (default: L1)")
    p.add_argument("--rung", required=True)
    p.add_argument("--release", required=True)
    p.add_argument("--results", type=Path, help="where the runs are stored (default: results/)")
    p.set_defaults(handler=report)


# ---------------------------------------------------------------- the rung's replies


def reply_sets(
    root: Path, release: str, level: "Level", rung: "Rung"
) -> tuple[dict[str, list[list[int] | None]], dict[str, str], dict[str, int]]:
    """Every set of the rung in prompt order: `reference` (the reference's own replies, §7.1),
    each control of the level file with stored replies, each row's accepted replies over its
    counted sessions (§5.1, §7.2: None at a prompt whose reply was not accepted); each set
    without replies, with why; and the start token each row
    with one proved its prompts after (§3.2). Each reply holds the request's reply tokens, or,
    in a row whose counted sessions declared end tokens, ended at one (§3.1)."""
    from iproofs.checks import row_sessions  # noqa: PLC0415
    from iproofs.end_tokens import reply_problem, row_ends  # noqa: PLC0415
    from iproofs.fidelity import (  # noqa: PLC0415
        RUN_RECORD,
        control_sets,
        row_replies,
        session_replies,
    )
    from iproofs.proved_prompt import row_start  # noqa: PLC0415
    from iproofs.top_token import NO_ROW  # noqa: PLC0415

    stored = control_sets(root, release, rung.id, rung.controls)
    if stored is None:
        raise IProofsError(ErrorKind.CONFIG, f"no {RUN_RECORD} under results/{release}/fidelity/"
                           f"{rung.id}: the rung's fidelity run (§7.1) is not stored")  # fmt: skip
    controls, causes = stored
    found: dict[str, list[list[int] | None]] = {k: list(v) for k, v in controls.items()}
    starts: dict[str, int] = {}
    ends: dict[str, frozenset[int]] = {}  # §3.1: a row whose replies may end early
    for system in sorted(rung.workloads):
        sessions = row_sessions(root, release, level, rung.id, system)
        start = row_start(s.run.manifest for s in sessions.counted.values())
        if start is not None:
            starts[system] = start
        declared = row_ends(s.run.manifest for s in sessions.counted.values())
        if declared is not None:
            ends[system] = declared
        by_slot = {slot: replies for slot, s in sessions.counted.items()
                   if (replies := session_replies(s.run.verified_run())) is not None}  # fmt: skip
        row = row_replies(by_slot, level.sessions.slots, rung.requests_per_session)
        if row is None:
            causes[system] = NO_ROW
        else:
            found[system] = row
    count, tokens = level.sessions.slots * rung.requests_per_session, level.request.output_tokens
    for ident, replies in found.items():
        problems = [p for r in replies if r is not None
                    and (p := reply_problem(r, tokens, ends.get(ident))) is not None]  # fmt: skip
        if len(replies) != count or problems:
            raise IProofsError(ErrorKind.INTEGRITY, f"{ident}: not {count} replies of {tokens} "
                               f"tokens ({len(replies)}; {'; '.join(problems[:3])})")  # fmt: skip
    return found, causes, starts


def _chosen(found: Mapping[str, object], causes: Mapping[str, str], sets: str | None) -> list[str]:
    """`--sets`, each with replies; by default every control and row that has them."""
    if not sets:
        for ident, cause in causes.items():
            print(f"top-token: {ident} left out: {cause}", file=sys.stderr)
        return [i for i in found if i != "reference"]
    chosen = [x for x in sets.split(",") if x]
    for ident in chosen:
        if ident in causes:
            raise IProofsError(ErrorKind.CONFIG, f"{ident} has no replies: {causes[ident]}")
        if ident not in found:
            raise IProofsError(ErrorKind.CONFIG, f"no set {ident!r} on this rung (sets: "
                               f"{', '.join(sorted([*found, *causes]))})")  # fmt: skip
    return chosen


def _todo(
    sets: Mapping[str, "Replies"],
    keys: Mapping[str, Mapping[int, str]],
    stored: Mapping[str, object],
    prompts: Sequence[Sequence[int]],
    limit: int | None,
    starts: Mapping[str, int] | None = None,
) -> list[dict[str, object]]:
    """The requests to send: each key not stored, once, in prompt order (the sets in the order
    given within a prompt), cut to the first `limit`; `keys` holds each set's key by prompt, a
    prompt with no reply (§5.1) none. A set in `starts` is sent the prompt as it was proved,
    after its start token (§3.2, §7.4)."""
    from iproofs.proved_prompt import proved_prompt  # noqa: PLC0415

    todo: list[dict[str, object]] = []
    seen = set(stored)
    for i, prompt in enumerate(prompts):
        for ident, replies in sets.items():
            key, reply = keys[ident].get(i), replies[i]
            if key is not None and reply is not None and key not in seen:
                seen.add(key)
                sent = proved_prompt(prompt, (starts or {}).get(ident))
                todo.append({"key": key, "prompt": sent, "reply": list(reply)})
    return todo[:limit] if limit is not None else todo


# ---------------------------------------------------------------- the identity (§7.4)


def _build(root: Path, system: str, image: str) -> str:
    """The digest of the image that holds the engine build: a local image's own, else the base
    the system's adapter stage is built over (§11.1: an image rebuilt over the same base is the
    same build), else the image's."""
    from iproofs.adapter import LOCAL_IMAGE_PREFIX  # noqa: PLC0415
    from iproofs.serialize import load_yaml  # noqa: PLC0415

    digest = image.split("@", 1)[1]
    if image.startswith(LOCAL_IMAGE_PREFIX):
        return digest
    base = load_yaml(root / "systems" / system / "system.yaml").get("base")
    return str(base["digest"]) if isinstance(base, dict) and base.get("digest") else digest


def _release_digest(
    root: Path, registry: "SchemaRegistry", rung: "Rung", record: Mapping[str, Any]
) -> str:
    """The digest of the reference files: the serving record's, or the listing digest of the
    files given (each file's sha256, recorded at fetch)."""
    from iproofs.model import ServingModel, load  # noqa: PLC0415
    from iproofs.provenance import listing_digest  # noqa: PLC0415
    from iproofs.serving import SERVING_DIR  # noqa: PLC0415

    if "serving" in record:
        doc = load(root / SERVING_DIR / f"{record['serving']}.yaml", registry)
        assert isinstance(doc, ServingModel)
        return doc.model.digest
    files: Mapping[str, str] = record["files"]
    return listing_digest({k: v.removeprefix("sha256:") for k, v in files.items()})


def _expected_gguf(runs: Sequence[tuple[str, Mapping[str, Any]]], ident: str) -> str | None:
    """The converted reference the stored runs of this identity record; stored runs that
    disagree stop the run (the conversion is not deterministic)."""
    found = {str(r["reference_gguf"]) for _, r in runs
             if r.get("identity_digest") == ident and r.get("reference_gguf")}  # fmt: skip
    if len(found) > 1:
        raise IProofsError(ErrorKind.INTEGRITY, f"the stored runs of reference {ident} "
                           f"converted different files: {sorted(found)}")  # fmt: skip
    return next(iter(found), None)


# ---------------------------------------------------------------- the rate check (§10)


class RateStop(Exception):
    """Raised in the main thread, inside the call, when the rate check stops it: the runner
    kills the call on the way out, as on its own limit."""


def saved_lines(path: Path) -> int:
    """The finished lines of the call's scores file so far (a line ends with its newline); a
    link is not read."""
    if path.is_symlink() or not path.is_file():
        return 0
    with path.open("rb") as f:
        return f.read().count(b"\n")


class RateWatch:
    """§10: reads the call's saves on a thread while the call runs and, when `check` says the
    call is late, sends the main thread `RATE_SIGNAL`, whose handler (`interrupt`) raises
    `RateStop` there while the call is under way."""

    def __init__(
        self,
        check: "RateCheck",
        scores: Path,
        requested: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.check, self.scores, self.requested, self.clock = check, scores, requested, clock
        self.saves: list[Save] = []
        self.reason: str | None = None
        self.calling = False
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._start = 0.0

    def __enter__(self) -> "RateWatch":
        self._start = self.clock()
        self.calling = True
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.calling = False
        self._done.set()
        self._thread.join()

    def interrupt(self, signum: int, frame: object) -> None:
        if self.calling:
            raise RateStop(self.reason)

    def record(self) -> dict[str, object]:
        saves = [{"seconds": s.seconds, "replies": s.units} for s in self.saves]
        return {"load_s": self.check.load_s, "unit_s": self.check.unit_s, "saves": saves}

    def _watch(self) -> None:
        from iproofs.rate_check import Save  # noqa: PLC0415

        main = threading.main_thread().ident
        while not self._done.wait(RATE_POLL_S):
            now = self.clock() - self._start
            lines = saved_lines(self.scores)
            if len(self.saves) < 2 and lines > (self.saves[-1].units if self.saves else 0):
                self.saves.append(Save(now, lines))
            self.reason = self.check.late(now, self.saves, self.requested)
            if self.reason is not None:
                if main is not None:
                    signal.pthread_kill(main, RATE_SIGNAL)
                return
            if self.check.settled(self.saves, self.requested):
                return


def rate_check(args: argparse.Namespace) -> "RateCheck | None":
    """--rate-load-s and --rate-unit-s, both or neither."""
    from iproofs.rate_check import RateCheck  # noqa: PLC0415

    load, unit = args.rate_load_s, args.rate_unit_s
    if load is None and unit is None:
        return None
    if load is None or unit is None or load < 0 or unit <= 0:
        raise IProofsError(ErrorKind.CONFIG, "the rate check takes --rate-load-s (from 0) and "
                           "--rate-unit-s (above 0) together (§10)")  # fmt: skip
    return RateCheck(load, unit)


# ---------------------------------------------------------------- run


def _next_name(folders: Sequence[Path], engine: str) -> str:
    """`<engine>-<k>`, k the first count no stored run or scores file of the folders takes."""
    k = 1
    while any((out / f"{kind}-{engine}-{k}.{ext}").exists() for out in folders
              for kind, ext in (("run", "json"), ("scores", "jsonl"))):  # fmt: skip
        k += 1
    return f"{engine}-{k}"


def finished(io: Path, wanted: Mapping[str, object], positions: int) -> dict[str, tuple[int, ...]]:
    """The lines the image finished, by key. A last line with no end is a request cut by a
    stop: it is not finished. Any other line that is not a score of a key this run asked for,
    one top token per position of its reply (§3.1, §7.4), stops the run: the image wrote what it
    was not asked."""
    from iproofs.adapter import read_untrusted  # noqa: PLC0415
    from iproofs.top_token import parse_line  # noqa: PLC0415

    path = io / "top-token" / "scores.jsonl"
    if not os.path.lexists(path):
        return {}
    text = read_untrusted(path, io, "/io/top-token/scores.jsonl", "prove", SCORES_CAP).decode()
    found: dict[str, tuple[int, ...]] = {}
    for n, line in enumerate(text.split("\n")[:-1], start=1):
        key, top = parse_line(line, positions)
        asked = wanted.get(key) if key is not None else None
        reply = asked.get("reply") if isinstance(asked, Mapping) else None
        if (key is None or top is None or not isinstance(reply, list)
                or len(top) != len(reply) or found.get(key, top) != top):  # fmt: skip
            raise IProofsError(ErrorKind.INTEGRITY, f"/io/top-token/scores.jsonl line {n} is "
                               f"not a score of a key this run asked for")  # fmt: skip
        found[key] = top
    return found


def _converted(io: Path) -> str | None:
    """The sha256 of the converted reference the image reports (llama.cpp), else None."""
    from iproofs.adapter import read_untrusted  # noqa: PLC0415

    path = io / "top-token" / "status.json"
    if not os.path.lexists(path):
        return None
    doc = json.loads(read_untrusted(path, io, "/io/top-token/status.json", "prove", 1 << 16))
    found = doc.get("reference_gguf") if isinstance(doc, dict) else None
    return str(found) if isinstance(found, str) else None


def _logs(io: Path, out: Path, name: str) -> dict[str, str]:
    """The call's logs into the rung folder, host paths redacted (AGENTS.md rule 7): a
    server's log (a line per request, megabytes) under raw/server-logs/<name>/, the others
    under logs/<name>/, the command log as commands-<name>.jsonl. Returns each by its path in
    the folder with the digest of the bytes stored."""
    from iproofs.adapter import read_untrusted  # noqa: PLC0415
    from iproofs.log.redact import Redactor  # noqa: PLC0415
    from iproofs.provenance import file_digest  # noqa: PLC0415

    redact = Redactor.from_host()
    stored: list[Path] = []
    src = io / "fidelity" / "logs"
    for f in sorted(src.glob("*")) if src.is_dir() else []:
        target = out / ("raw/server-logs" if f.name.startswith("server-") else "logs") / name
        target.mkdir(parents=True, exist_ok=True)
        (target / f.name).write_text(redact(f.read_text(errors="replace")))
        stored.append(target / f.name)
    if os.path.lexists(io / "commands.jsonl"):  # a link or fifo is refused, the size capped
        data = read_untrusted(io / "commands.jsonl", io, "/io/commands.jsonl", "prove", 64 << 20)
        (out / f"commands-{name}.jsonl").write_text(redact(data.decode(errors="replace")))
        stored.append(out / f"commands-{name}.jsonl")
    return {p.relative_to(out).as_posix(): file_digest(p) for p in stored}


def run(args: argparse.Namespace) -> int:  # noqa: PLR0915 (one record, built in order)
    """`iproofs top-token run`. Prints the record's path; exit 4 when a call failed or the run
    stopped before every request was stored, 0 otherwise."""
    from iproofs.fidelity import RUN_RECORD, fidelity_dir, read_replies  # noqa: PLC0415
    from iproofs.level import load_level, record_level, rung_prompts  # noqa: PLC0415
    from iproofs.provenance import file_digest, git_state  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.serialize import write_jsonl  # noqa: PLC0415
    from iproofs.top_token import (  # noqa: PLC0415
        RUN_SCHEMA,
        identity_digest,
        read_scores,
        runs,
        score_key,
        top_token_dir,
    )

    if args.limit is not None and args.limit < 1:
        raise IProofsError(ErrorKind.CONFIG, "--limit takes a count from 1")
    check = rate_check(args)
    started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    root = fid._root()
    registry = SchemaRegistry.from_tree(root / "schema")
    level = load_level(root, args.level, registry=registry)
    rung = level.rung(args.rung)
    positions = level.request.output_tokens
    work = args.work or Path("fidelity-work") / args.release / rung.id / "top-token"
    io = work / "io"
    io.mkdir(parents=True, exist_ok=True)
    prompts = rung_prompts(read_replies(args.prompts_dir / "prompts.jsonl"), level, rung)
    prompts_digest = write_jsonl(io / "prompts.jsonl", prompts)
    tree = args.tree.resolve() if args.tree else root
    stored_run = json.loads((fidelity_dir(tree / "results", args.release, rung.id)
                             / RUN_RECORD).read_text())  # fmt: skip
    if stored_run.get("prompts_digest") != prompts_digest:
        raise IProofsError(ErrorKind.INTEGRITY, "these prompts are not the ones the rung's "
                           "fidelity run answered")  # fmt: skip
    found, causes, every_start = reply_sets(tree, args.release, level, rung)
    sets = {i: found[i] for i in _chosen(found, causes, args.sets)}
    starts = {i: every_start[i] for i in sets if i in every_start}
    out = top_token_dir(args.results or tree / "results", args.release, rung.id)
    out.mkdir(parents=True, exist_ok=True)
    # the folder this run writes, and the tree's own, whose stored runs it continues
    folders = list(dict.fromkeys((out, top_token_dir(tree / "results", args.release, rung.id))))
    name = args.name or _next_name(folders, args.engine)
    if any((out / f).exists() for f in (f"run-{name}.json", f"scores-{name}.jsonl")):
        raise IProofsError(ErrorKind.CONFIG, f"a run named {name} is stored under {out} (§12: "
                           "records are never edited); give another --name")  # fmt: skip
    system = fid.SYSTEMS[args.engine]
    containers, image = fid._containers(root, args, registry, system)
    info, said = fid._call(containers, image, io, {"subcommand": "info"}, None, args, "info")
    if info["exit_code"] != 0 or not said:
        raise IProofsError(ErrorKind.ADAPTER, f"{system} info failed: {info['stderr_tail']}")
    commit = str(said.get("upstream_commit"))
    pinned = fid._engine_pin(root, level, system)
    if pinned is not None and commit != pinned:
        raise IProofsError(ErrorKind.INTEGRITY, f"the image runs {args.engine} {commit}, the "
                           f"pin is {pinned}")  # fmt: skip
    reference_dir, reference = fid._reference_dir(root, registry, rung, args.reference_dir)
    reference_dir, dropped = fid._convertible(args, reference_dir, work / "models" / "reference")
    if dropped is not None:
        reference = {**reference, "mask_buffers": dropped}
    identity = {
        "engine": fid.TOOLS[args.engine],
        "commit": commit,
        "build": _build(root, system, image),
        "dtype": rung.reference.dtype,
        "release": _release_digest(root, registry, rung, reference),
        "mask_copy": dropped["copy_sha256"] if dropped is not None else None,
    }
    ident = identity_digest(identity)
    keys = {i: {k: score_key(ident, prompts_digest, k, r, starts.get(i))
                for k, r in enumerate(replies) if r is not None}
            for i, replies in sets.items()}  # fmt: skip
    scored = {k: v for f in folders for k, v in read_scores(f, positions).items()}
    todo = _todo(sets, keys, scored, prompts, args.limit, starts)
    expected = _expected_gguf([r for f in folders for r in runs(f)], ident)
    commit_sha, dirty = git_state(root)
    record: dict[str, Any] = {
        "schema": RUN_SCHEMA,
        "name": name,
        "level": record_level(root, level, rung.id),
        "rung": rung.id,
        "release": args.release,
        "started": started,
        "identity": identity,
        "identity_digest": ident,
        "reference": reference,
        "reference_gguf": None,
        "prompts_digest": prompts_digest,
        "image": image,
        "adapter": {k: said.get(k) for k in ("adapter_commit", "adapter_dirty")},
        "harness": {"git_commit": commit_sha, "git_dirty": dirty},
        "gpus": list(args.gpus),
        "slots": args.slots,
        "limit": args.limit,
        "sets": {i: list(k.values()) for i, k in keys.items()},
        **({"starts": starts} if starts else {}),  # §3.2: only a rung with such a row
        "requested": len(todo),
        "stored": 0,
        "scores": None,
        "logs": {},
        "stopped": None,
        "rate_check": None,
        "calls": [info],
    }
    if not todo:
        print(f"top-token: every key of {', '.join(sets)} is stored at reference {ident}",
              file=sys.stderr)  # fmt: skip
        return 0
    shutil.rmtree(io / "top-token", ignore_errors=True)
    shutil.rmtree(io / "fidelity", ignore_errors=True)
    (io / "commands.jsonl").unlink(missing_ok=True)
    (io / REQUESTS).write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in todo))
    wanted = {str(r["key"]): r for r in todo}

    watch = RateWatch(check, io / "top-token" / "scores.jsonl", len(todo)) if check else None

    def finish(stopped: str | None = None, seconds: float = 0.0) -> int:
        """Stores what the call finished and writes the record; with `stopped`, from the stop
        signal's handler or the rate check, so a cut run keeps its finished lines."""
        lines = finished(io, wanted, positions)
        if lines:
            path = out / f"scores-{name}.jsonl"
            path.write_text("".join(json.dumps({"key": k, "top": list(lines[k])},
                                               separators=(",", ":")) + "\n"
                                    for k in wanted if k in lines))  # fmt: skip
            record["scores"] = {"file": path.name, "digest": file_digest(path)}
        if stopped:
            cut = {"call": "top-token", "step": "prove", "exit_code": 124, "seconds": seconds,
                   "stderr_tail": [stopped], "phases": []}  # fmt: skip
            record["calls"].append(cut)
        record.update({"reference_gguf": _converted(io), "stored": len(lines), "stopped": stopped,
                       "logs": _logs(io, out, name),
                       "rate_check": watch.record() if watch else None})  # fmt: skip
        print(fid._write_checked(registry, RUN_SCHEMA, out / f"run-{name}.json", record))
        ok = all(c["exit_code"] == 0 for c in record["calls"]) and len(lines) == len(todo)
        return 0 if ok and not stopped else 4

    def on_stop(signum: int, frame: object) -> None:
        # the job's deadline (`timeout` sends SIGTERM): keep what finished, then leave
        try:
            finish(f"stopped by signal {signum} (the job's deadline)")
        finally:
            os._exit(124)

    job = {"subcommand": "prove", "call": "top-token", "rung": rung.id, "model_dir": "/models",
           "dtype": rung.reference.dtype, "requests_file": f"/io/{REQUESTS}", "slots": args.slots,
           **({"expect_reference_gguf": expected} if expected else {})}  # fmt: skip
    previous = signal.signal(signal.SIGTERM, on_stop)
    before = signal.signal(RATE_SIGNAL, watch.interrupt) if watch else None
    began = time.monotonic()
    try:
        with watch or contextlib.nullcontext():
            call, _ = fid._call(containers, image, io, job, reference_dir, args, "top-token")
    except RateStop as stop:
        print(f"top-token: the rate check stopped the call: {stop}", file=sys.stderr)
        return finish(f"stopped by the rate check: {stop}", time.monotonic() - began)
    finally:
        signal.signal(signal.SIGTERM, previous)
        if watch:
            signal.signal(RATE_SIGNAL, before)
    record["calls"].append(call)
    return finish()


# ---------------------------------------------------------------- report


def report(args: argparse.Namespace) -> int:
    """`iproofs top-token report`: prints the rung's figures at its newest run's identity."""
    from iproofs.level import load_level  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.top_token import rung_block, rung_scores, runs, top_token_dir  # noqa: PLC0415

    root = fid._root()
    level = load_level(root, args.level, registry=SchemaRegistry.from_tree(root / "schema"))
    rung = level.rung(args.rung)
    out = top_token_dir(args.results or root / "results", args.release, rung.id)
    stored = runs(out) if out.is_dir() else []
    scored = rung_scores(out, level.request.output_tokens,
                         str(stored[-1][1]["prompts_digest"])) if stored else None  # fmt: skip
    if scored is None:
        raise IProofsError(ErrorKind.CONFIG, f"no top-token run stored under {out}")
    found, causes, starts = reply_sets(root, args.release, level, rung)
    block = rung_block(scored, found, causes, {c.id: c.kind for c in rung.controls}, starts)
    doc = {"rung": rung.id, "release": args.release, "prompts_digest": scored.prompts_digest,
           **block}  # fmt: skip
    print(json.dumps(doc, indent=2))
    return 0
