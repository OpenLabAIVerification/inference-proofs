"""Adapter job and output files, container invocation, path safety (STANDARD.md §5.2).

Everything an adapter writes is untrusted input (AGENTS.md hard rule 7). Messages name
container-side paths (`/io/...`) only, so no host path reaches a record.
"""

import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

from iproofs.end_tokens import reply_problem
from iproofs.errors import ErrorKind, IProofsError
from iproofs.measure import Capture, drain, join_all, kill_group, timed_call
from iproofs.model import AdapterOut, System, load
from iproofs.schema import SchemaRegistry

# 128 MiB: a Level 1 serving ladder returns about 8,200 replies of 512 token ids (§4.5)
MAX_OUT_JSON_BYTES = 128 * 1024 * 1024
DEFAULT_MAX_PROOF_PARTS = 10_000
DEFAULT_MAX_PROOF_BYTES = 64 * 1024**3  # per part


def _adapter_error(message: str, step: str) -> IProofsError:
    return IProofsError(ErrorKind.ADAPTER, message, step=step)


@dataclass(frozen=True, slots=True)
class IoDirs:
    """Host directories mounted at `/io` and, except for verify, `/models`. `state`: the
    in-place state folder the harness linked at /io/state (STANDARD.md §10.5), whose paths map
    into it; None where /io/state is part of io."""

    io: Path
    models: Path | None = None
    state: Path | None = None

    def host(self, container_path: str, step: str) -> Path:
        """Map an absolute container path to the host, refusing anything that escapes."""
        pure = PurePosixPath(container_path)
        if not pure.is_absolute() or ".." in pure.parts:
            raise _adapter_error(f"path {container_path!r} is not an absolute /io path", step)
        if pure.parts[1:3] == ("io", "state") and self.state is not None:
            root, pure = self.state, PurePosixPath("/", *pure.parts[2:])
        elif pure.parts[1:2] == ("io",):
            root = self.io
        elif pure.parts[1:2] == ("models",) and self.models is not None:
            root = self.models
        else:
            raise _adapter_error(f"path {container_path!r} is outside /io and /models", step)
        host = root.joinpath(*pure.parts[2:])
        if not host.resolve().is_relative_to(root.resolve()):
            raise _adapter_error(f"path {container_path!r} escapes its mount", step)
        return host


def real_dir(path: Path) -> bool:
    """True when `path` is itself a directory: a symlink to one is not."""
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def check_tree(root: Path, inside: Path, what: str, step: str) -> None:
    """A directory an adapter wrote, before the harness moves, copies or mounts it: a real
    directory under `inside`, holding only real directories and regular files (no symlink,
    device or fifo), so nothing it names lies outside the io dir."""
    if not real_dir(root) or not root.resolve().is_relative_to(inside.resolve()):
        raise _adapter_error(f"{what} is not a directory inside /io", step)
    for top, dirs, files in os.walk(root):  # never follows a link
        for name in [*dirs, *files]:
            mode = (Path(top) / name).lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise _adapter_error(f"{what} holds {name!r}, not a regular file", step)


def read_untrusted(path: Path, inside: Path, what: str, step: str, cap: int) -> bytes:
    """An adapter-written file, read once: a regular file itself (no symlink, fifo or device)
    under `inside`, at most `cap` bytes. It is opened without following a link and without
    blocking, then checked on the open descriptor, so a swap after a check is caught too."""
    if not path.parent.resolve().is_relative_to(inside.resolve()):
        raise _adapter_error(f"{what} resolves outside /io", step)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise _adapter_error(f"{what} is missing or not a regular file", step) from e
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise _adapter_error(f"{what} is not a regular file", step)
        data = f.read(cap + 1)
    if info.st_size > cap or len(data) > cap:
        raise _adapter_error(f"{what} is larger than {cap} bytes", step)
    return data


def answer_dirs(io: Path) -> IoDirs:
    """io as a container runner reads an answer's paths: an io/state link counts as the state
    it names. The runner reads each file it takes through its own IoDirs, which takes such a
    link only where it linked an in-place state itself (Runner._io_dirs, §10.5)."""
    link = io / "state"
    return IoDirs(io, state=link.resolve() if link.is_symlink() else None)


def read_out(dirs: IoDirs, registry: SchemaRegistry, step: str) -> AdapterOut:
    """Read /io/out.json: size cap, stdlib parser, schema validation before any field is used."""
    path = dirs.io / "out.json"
    if not path.is_file() or path.is_symlink():
        raise _adapter_error("/io/out.json is missing or not a regular file", step)
    if path.stat().st_size > MAX_OUT_JSON_BYTES:
        raise _adapter_error(f"/io/out.json is larger than {MAX_OUT_JSON_BYTES} bytes", step)
    try:
        out = load(path, registry)
    except IProofsError as e:
        raise _adapter_error(f"/io/out.json is invalid: {e.message}", step) from e
    if not isinstance(out, AdapterOut) or out.subcommand != step:
        raise _adapter_error(f"/io/out.json is not an out file for {step}", step)
    for container_path in (
        *(out.verifier_files or ()),
        *(out.prover_files or ()),
        *(out.log_files or ()),
        *((out.binding_report,) if out.binding_report else ()),
    ):
        dirs.host(container_path, step)
    return out


def check_proofs(dirs: IoDirs, out: AdapterOut, system: System) -> list[str]:
    """INV-ADAPTER-6 and INV-ADAPTER-8 over /io/proofs after `prove`; returns warnings."""
    step = "prove"
    max_parts = system.max_proof_parts or DEFAULT_MAX_PROOF_PARTS
    max_bytes = system.max_proof_bytes or DEFAULT_MAX_PROOF_BYTES
    root = dirs.io / "proofs"
    if root.is_symlink() or (root.exists() and not real_dir(root)):
        raise _adapter_error("/io/proofs is not a directory", step)
    warnings: list[str] = []
    released: dict[str, Path] = {}
    for entry in sorted(root.iterdir()) if root.is_dir() else []:
        name = f"/io/proofs/{entry.name}"
        mode = entry.lstat().st_mode
        if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
            raise _adapter_error(f"{name} is not a directory", step)
        if entry.name.startswith(".tmp-"):
            warnings.append(f"{name}: unreleased temporary proof directory ignored")
            continue
        released[entry.name] = entry
    listed = {p.proof_id: p for p in out.proofs or ()}
    if len(listed) != len(out.proofs or ()):
        ids = [p.proof_id for p in out.proofs or ()]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        raise _adapter_error(f"INV-ADAPTER-6: proof ids listed twice {twice}", step)
    if set(listed) != set(released):
        unlisted = sorted(set(released) - set(listed))
        unreleased = sorted(set(listed) - set(released))
        raise _adapter_error(
            f"INV-ADAPTER-6: released but not listed {unlisted}, listed but not released "
            f"{unreleased}",
            step,
        )
    for proof_id, directory in released.items():
        parts = sorted(directory.iterdir())
        if len(parts) > max_parts:
            raise _adapter_error(
                f"/io/proofs/{proof_id} has {len(parts)} parts, cap {max_parts}", step
            )
        names = set()
        for part in parts:
            where = f"/io/proofs/{proof_id}/{part.name}"
            mode = part.lstat().st_mode
            if not stat.S_ISREG(mode):  # symlinks, devices, fifos and subdirectories
                raise _adapter_error(f"INV-ADAPTER-8: {where} is not a regular file", step)
            if part.stat().st_size > max_bytes:
                raise _adapter_error(f"{where} is larger than the {max_bytes}-byte cap", step)
            names.add(part.name)
        if names != set(listed[proof_id].parts):
            raise _adapter_error(
                f"/io/proofs/{proof_id}: parts on disk {sorted(names)} != listed "
                f"{sorted(listed[proof_id].parts)}",
                step,
            )
    return warnings


def check_requests(
    out: AdapterOut,
    output_tokens: int,
    requests: int | None = None,
    ends: Collection[int] | None = None,
) -> None:
    """INV-REQ-2 (§2 Request, §3.1, §6.1 REPLY): the proofs of one request claim, joined in
    order, exactly the workload's output tokens, so the request shape printed beside a
    per-request figure is what `verify` is given (the harness passes each proof's
    `claimed_output` from its own record). With `ends`, the end tokens the system declares
    (§3.1), a request's reply holds 1 to `output_tokens` tokens and no declared end token before
    its last (`iproofs.end_tokens.reply_problem`). With
    `requests`, every proof names one of the job's requests."""
    replies: dict[int, list[int]] = {}
    for proof in out.proofs or ():
        if requests is not None and not 0 <= proof.request_index < requests:
            raise _adapter_error(
                f"proof {proof.proof_id} names request {proof.request_index}; the job has "
                f"{requests}",
                "prove",
            )
        replies.setdefault(proof.request_index, []).extend(proof.claimed_output)
    if ends is None:  # every reply holds exactly the shape's tokens
        wrong: dict[int, object] = {i: len(r) for i, r in sorted(replies.items())
                                    if len(r) != output_tokens}  # fmt: skip
        rule = ""
    else:
        wrong = {i: problem for i, reply in sorted(replies.items())
                 if (problem := reply_problem(reply, output_tokens, ends)) is not None}  # fmt: skip
        rule = f", ending early only at a declared end token {sorted(ends)}"
    if wrong:
        raise _adapter_error(
            f"INV-REQ-2: output tokens claimed per request {wrong}, the workload's shape has "
            f"{output_tokens}{rule}",
            "prove",
        )


# ---------------------------------------------------------------- container invocation

IMAGE_RE = re.compile(r"^[^@\s]+@sha256:[0-9a-f]{64}$")
LOCAL_IMAGE_PREFIX = "local/"  # repository of an image built here and never pushed
ADAPTER_UID = "10001"
VERIFY_MEMORY = "32g"
SHM_SIZE = "8g"  # SP1 peaked at 3.34 GiB; matches reference profiles' shm_gib_min: 8
_SHM_SIZE_RE = re.compile(r"^([1-9][0-9]*)([bkmgBKMG]?)$")
_SIZE_UNITS = {"": 1, "b": 1, "k": 1024, "m": 1024**2, "g": 1024**3}
STDERR_TAIL = 50
# §6.2: subcommands an adapter may implement; `info` lists those it does
# (`optional_subcommands`), and one it does not list is unsupported and never called.
OPTIONAL_SUBCOMMANDS = ("perturb", "mutate_reply", "verifier_setup")
# §6.4: the calls a verifier host makes, which never see the weights
NO_MODEL_CALLS = ("verify", "verifier_setup")
# Calls that run on the verifier's CPUs with no GPU: `verify`, `verifier_setup`, and the
# adapter's `mutate_reply` (§6.2), which a verifier host runs for C1. Every other call of a job
# sees its bound GPUs, `perturb` included: FlashProve's committed form of W is made only on
# them (§6.2). One list, read by the runner and by both container runners.
NO_GPU_CALLS = ("verify", "mutate_reply", "verifier_setup")
# §6.4: the trace around a level run's verify process, written to TRACE_FILE in the
# call's trace directory (mounted at /trace in a container).
# -y prints the path behind each descriptor, so a relative open resolves (§6.4).
STRACE_ARGS = ("-f", "-y", "--seccomp-bpf", "-e", "trace=open,openat,openat2", "-o")
TRACE_FILE = "strace.txt"
TRACE_MOUNT = "/trace"
# Under docker the image's own shell runs strace when the image has it, else the entrypoint
# alone; the trace file then does not exist, and the record says no tool ran.
TRACE_SH = (
    "if command -v strace >/dev/null 2>&1; then "
    f'exec strace {" ".join(STRACE_ARGS)} {TRACE_MOUNT}/{TRACE_FILE} "$@"; fi; exec "$@"'
)


@dataclass(frozen=True, slots=True)
class StepResult:
    """One adapter call. Samples and release times join in iproofs.measure."""

    step: str
    started_mono_ns: int
    ended_mono_ns: int
    exit_code: int
    out: AdapterOut | None  # validated adapter-out document; None when the call failed
    stderr_tail: tuple[str, ...]
    argv: tuple[str, ...] = ()  # what was invoked, recorded in the manifest after redaction


class ContainerRunner(Protocol):
    def run(  # noqa: PLR0913 (the one call signature)
        self,
        image: str,
        subcommand: str,
        io_dir: Path,
        *,
        models_dir: Path | None,
        gpu: int | str | None,
        cpuset: str,
        mems: str,
        memory: str | None,
        timeout_s: float,
        ro_mounts: Sequence[tuple[Path, str]] = (),
        log_sinks: Sequence[Capture] = (),
        trace_dir: Path | None = None,
        on_exit: Callable[[], None] | None = None,
    ) -> StepResult: ...


def check_image(image: str) -> str:
    """INV-ADAPTER-3: images are referenced by digest, never by tag alone."""
    if not IMAGE_RE.fullmatch(image):
        raise IProofsError(ErrorKind.CONFIG, f"image {image!r} is not <repository>@sha256:<digest>")
    return image


def parse_shm_size(size: str) -> int:
    """Parse a positive Docker `--shm-size` value (`<n>[b|k|m|g]`) into bytes."""
    m = _SHM_SIZE_RE.fullmatch(size)
    if m is None:
        raise IProofsError(ErrorKind.CONFIG, f"invalid --shm-size {size!r}; expected <n>[b|k|m|g]")
    return int(m.group(1)) * _SIZE_UNITS[m.group(2).lower()]


def docker_create_argv(  # noqa: PLR0913 (mirrors ContainerRunner.run)
    image: str,
    subcommand: str,
    io_dir: Path,
    *,
    models_dir: Path | None,
    gpu: int | str | None,
    cpuset: str,
    mems: str,
    memory: str | None,
    tmpfs: str = "1g",
    shm_size: str = SHM_SIZE,
    ro_mounts: Sequence[tuple[Path, str]] = (),
    cgroup_parent: str | None = None,
    trace_dir: Path | None = None,
    entrypoint: Sequence[str] = (),
) -> list[str]:
    """`docker create` arguments for one adapter call (§5.2). With
    `trace_dir` (a level run's verify, §6.4) the container runs the image's
    `entrypoint` through its shell, under strace when the image has it, writing the trace to
    `trace_dir` mounted at /trace."""
    parse_shm_size(shm_size)
    argv = [
        "docker",
        "create",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "4096",
        "--user",
        f"{ADAPTER_UID}:{ADAPTER_UID}",
        "--cpuset-cpus",
        cpuset,
        "--cpuset-mems",
        mems,
        "--tmpfs",
        f"/tmp:rw,size={tmpfs},mode=1777",
        "--shm-size",
        shm_size,
        "-v",
        f"{io_dir.resolve()}:/io:rw",  # docker reads a relative path as a volume name
    ]
    if cgroup_parent is not None:  # G-2: counters outlive the container
        argv += ["--cgroup-parent", cgroup_parent]
    for (
        host,
        target,
    ) in ro_mounts:  # recorded commitment files over their /io paths (AGENTS.md hard rule 6)
        if ":" in f"{host.resolve()}{target}":  # `-v` splits on it: the mount would be another
            raise _adapter_error(f"{target}: a commitment file path holds ':'", subcommand)
        argv += ["-v", f"{host.resolve()}:{target}:ro"]
    if subcommand in NO_MODEL_CALLS:
        argv += ["--memory", VERIFY_MEMORY]  # never a GPU, never the weights
        if trace_dir is not None and subcommand == "verify":
            if not entrypoint:
                raise IProofsError(ErrorKind.CONFIG, f"{image}: no ENTRYPOINT to trace")
            argv += ["-v", f"{trace_dir.resolve()}:{TRACE_MOUNT}:rw", "--entrypoint", "/bin/sh"]
            command = ["-c", TRACE_SH, "sh", *entrypoint, subcommand]
            return [*argv, docker_ref(image), *command, "/io/job.json", "/io/out.json"]
    else:
        if models_dir is not None:
            argv += ["-v", f"{models_dir.resolve()}:/models:ro"]
        if gpu is not None and subcommand not in NO_GPU_CALLS:  # a list needs docker's quoted form
            argv += ["--gpus", f'"device={gpu}"' if "," in str(gpu) else f"device={gpu}"]
        if memory is not None:
            argv += ["--memory", memory]
    return [*argv, docker_ref(image), subcommand, "/io/job.json", "/io/out.json"]


def docker_ref(image: str) -> str:
    """The reference docker resolves: a `local/` image is not pushed, so docker knows it only
    by image ID (digest_kind config, §11.1); a pushed image goes by manifest digest."""
    check_image(image)
    return image.split("@", 1)[1] if image.startswith(LOCAL_IMAGE_PREFIX) else image


def give_io_to_adapter(io_dir: Path) -> None:
    """§5.2: the io dir belongs to the adapter's uid. Root chowns it. A process that already
    runs as the adapter's uid (a hosted container started as that user) leaves it as created:
    opening it would let other accounts replace its folders, which an adapter may rightly refuse
    (FlashProve's calibrate.py does). Any other uid (a development host running docker as
    itself) opens the directories to all with the sticky bit set, so the container can write
    but no other account can rename or remove what it does not own."""
    paths = [io_dir, *io_dir.rglob("*")]
    euid = os.geteuid()
    for path in paths:
        if path.is_symlink():
            continue
        if euid == 0:
            os.chown(path, int(ADAPTER_UID), int(ADAPTER_UID))
        elif euid != int(ADAPTER_UID) and path.is_dir() and path.stat().st_uid == euid:
            path.chmod(0o1777)


def _docker_output(argv: list[str]) -> str:
    try:
        return subprocess.run(argv, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise IProofsError(ErrorKind.ENVIRONMENT, f"{' '.join(argv[:3])} failed: {e}") from e


def _tail(text: str) -> tuple[str, ...]:
    return tuple(text.splitlines()[-STDERR_TAIL:])


class DockerRunner:
    """Runs adapter calls with the docker CLI; the only place a container is started.
    Timing goes through `iproofs.measure.timed_call` (§4.2, INV-ARCH-4)."""

    MODE = "docker"  # a verify-trace record's `mode` (§6.4)

    def __init__(
        self,
        registry: SchemaRegistry,
        clock: Callable[[], int] = time.monotonic_ns,
        inspect: Callable[[list[str]], str] | None = None,
        *,
        shm_size: str = SHM_SIZE,
    ):
        self.registry = registry
        self.clock = clock
        self.inspect = inspect or _docker_output
        self.shm_bytes = parse_shm_size(shm_size)
        self.shm_size = shm_size
        self._entrypoints: dict[str, tuple[str, ...]] = {}

    def entrypoint(self, image: str) -> tuple[str, ...]:
        """The image's ENTRYPOINT as docker records it (`docker image inspect`), once per
        image: a traced verify runs it under the image's shell (§6.4)."""
        if image not in self._entrypoints:
            argv = ["docker", "image", "inspect", "--format", "{{json .Config.Entrypoint}}",
                    docker_ref(image)]  # fmt: skip
            try:
                found = json.loads(self.inspect(argv))
            except ValueError as e:
                raise IProofsError(ErrorKind.ENVIRONMENT, f"{image}: unreadable ENTRYPOINT") from e
            if not isinstance(found, list) or not all(isinstance(a, str) for a in found):
                raise IProofsError(ErrorKind.CONFIG, f"{image}: no exec-form ENTRYPOINT")
            self._entrypoints[image] = tuple(found)
        return self._entrypoints[image]

    def run(  # noqa: PLR0913 (the one call signature)
        self,
        image: str,
        subcommand: str,
        io_dir: Path,
        *,
        models_dir: Path | None,
        gpu: int | str | None,
        cpuset: str,
        mems: str,
        memory: str | None,
        timeout_s: float,
        ro_mounts: Sequence[tuple[Path, str]] = (),
        log_sinks: Sequence[Capture] = (),
        trace_dir: Path | None = None,
        on_exit: Callable[[], None] | None = None,
    ) -> StepResult:
        """`on_exit` runs once the container is gone, before its out.json is read."""
        traced = trace_dir is not None and subcommand == "verify"
        if traced:
            assert trace_dir is not None
            give_io_to_adapter(trace_dir)  # strace runs as the adapter uid in the container
        argv = docker_create_argv(
            image,
            subcommand,
            io_dir,
            models_dir=models_dir,
            gpu=gpu,
            cpuset=cpuset,
            mems=mems,
            memory=memory,
            shm_size=self.shm_size,
            ro_mounts=ro_mounts,
            trace_dir=trace_dir if traced else None,
            entrypoint=self.entrypoint(image) if traced else (),
        )
        give_io_to_adapter(io_dir)
        try:
            call = timed_call(argv, timeout_s, clock=self.clock, sinks=log_sinks)
        except IProofsError as e:
            e.step = subcommand
            raise
        if on_exit is not None:
            on_exit()
        ok = call.exit_code == 0
        out = read_out(answer_dirs(io_dir), self.registry, subcommand) if ok else None
        return StepResult(
            subcommand,
            call.start_ns,
            call.end_ns,
            call.exit_code,
            out,
            _tail(call.stderr),
            tuple(argv),
        )


class InProcessRunner:
    """Runs an adapter entrypoint as a local process with the same job.json and out.json
    contract, mapping /io and /models through IPROOFS_IO and IPROOFS_MODELS (tests, CI)."""

    def __init__(
        self,
        entrypoint: Path,
        registry: SchemaRegistry,
        env: Mapping[str, str] | None = None,
        clock: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        self.entrypoint = entrypoint
        self.registry = registry
        self.env = dict(env or {})
        self.clock = clock

    def run(  # noqa: PLR0913 (the one call signature)
        self,
        image: str,
        subcommand: str,
        io_dir: Path,
        *,
        models_dir: Path | None,
        gpu: int | str | None,
        cpuset: str,
        mems: str,
        memory: str | None,
        timeout_s: float,
        ro_mounts: Sequence[tuple[Path, str]] = (),
        log_sinks: Sequence[Capture] = (),
        trace_dir: Path | None = None,
        on_exit: Callable[[], None] | None = None,
    ) -> StepResult:
        """`ro_mounts` are neither placed nor enforced here (tests and CI): the adapter reads
        what its own earlier calls left at those paths. `HostedRunner` places them. With
        `trace_dir` a verify runs under strace when strace is on the call's PATH (the image's,
        hosted), writing `trace_dir`/strace.txt. The call runs in its own session, and whatever
        it leaves running is killed when it ends, as a container's removal would; `on_exit`
        runs then, before its out.json is read."""
        argv, env = self._command(subcommand, io_dir, models_dir, gpu, cpuset, ro_mounts)
        recorded = self._recorded(argv)
        tool = shutil.which("strace", path=env.get("PATH")) if trace_dir is not None else None
        if tool is not None and trace_dir is not None and subcommand == "verify":
            trace = [*STRACE_ARGS, str(trace_dir / TRACE_FILE)]
            argv = [tool, *trace, *argv]
            recorded = (recorded[0], "strace", *trace, *recorded[1:])
        err = Capture()
        start = self.clock()
        proc = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)  # fmt: skip
        threads = drain(proc, [Capture(), *log_sinks[:1]], [err, *log_sinks[1:2]])
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired as e:
            raise IProofsError(
                ErrorKind.TIMEOUT, f"{subcommand} exceeded {timeout_s} s", step=subcommand
            ) from e
        finally:  # on a timeout, an interrupt or a normal exit alike
            kill_group(proc)
            join_all(threads)
            self._ended()
        end = self.clock()
        if on_exit is not None:
            on_exit()
        ok = proc.returncode == 0
        out = read_out(answer_dirs(io_dir), self.registry, subcommand) if ok else None
        return StepResult(subcommand, start, end, proc.returncode, out, _tail(err.text()), recorded)

    def _command(
        self,
        subcommand: str,
        io_dir: Path,
        models_dir: Path | None,
        gpu: int | str | None,
        cpuset: str,
        ro_mounts: Sequence[tuple[Path, str]],
    ) -> tuple[list[str], dict[str, str]]:
        argv = [sys.executable, str(self.entrypoint), subcommand, "/io/job.json", "/io/out.json"]
        env = {**os.environ, **self.env, "IPROOFS_IO": str(io_dir)}
        if models_dir is not None and subcommand not in NO_MODEL_CALLS:
            env["IPROOFS_MODELS"] = str(models_dir)
        return argv, env

    def _recorded(self, argv: list[str]) -> tuple[str, ...]:
        return ("in-process", *argv[1:])

    def _ended(self) -> None:
        """After every call, once nothing of it runs."""


# Names a provider adds to its container's environment (access keys, ports, addresses, job
# identifiers); the adapter gets the image's own environment, never these (AGENTS.md rule 7).
# Hugging Face Jobs adds JOB_ID, ACCELERATOR, CPU_CORES, MEMORY and HF_NETWORK_GROUP_* (its
# jobs-configuration page, read 2026-11-08). The IPROOFS_* names are those the job command of
# docs/runbooks/hf-jobs.md passes with `hf jobs run -e` (commit, upload target, label, budget,
# GPU or GPUs, profile, and the engine image of a development install); they belong to the job
# script, and the upload target names an account. A secret's name matches in any case.
PROVIDER_ENV = re.compile(r"^(VAST_|CONTAINER_|PUBLIC_|SSH_|JUPYTER|OPEN_BUTTON|DIRECT_|PORTAL_"
                          r"|HF_NETWORK_GROUP_)"
                          r"|^(HOSTNAME|GPU_COUNT|NV_GPU|JOB_ID|ACCELERATOR|CPU_CORES|MEMORY)$"
                          r"|^IPROOFS_(COMMIT|UPLOAD|UPLOAD_DIR|LABEL|JOB_BUDGET_S|GPU|GPUS|PROFILE"
                          r"|DEV_IMAGE|IMAGE|LEAN)$"
                          r"|(?i:KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH|COOKIE|BEARER)"
                          )  # fmt: skip


def image_environment(environ: str) -> dict[str, str]:
    """The environment the image declares, from the container's first process
    (`/proc/1/environ`), without the provider's additions."""
    pairs = (e.partition("=") for e in environ.split("\0") if "=" in e)
    return {k: v for k, _, v in pairs if not PROVIDER_ENV.search(k)}


# As root, a hosted call runs as the adapter uid with no capabilities (§5.2: --user,
# --cap-drop ALL and no-new-privileges under docker).
DROP_TO_ADAPTER = ("setpriv", f"--reuid={ADAPTER_UID}", f"--regid={ADAPTER_UID}", "--clear-groups",
                   "--inh-caps=-all", "--bounding-set=-all", "--no-new-privs")  # fmt: skip


# Directories any process may write that outlive a hosted call: docker gives each call a new
# /tmp, and a new /dev/shm and /var/tmp with each container.
SCRATCH_DIRS = (Path("/tmp"), Path("/dev/shm"), Path("/var/tmp"))


def fresh_tmp(tmp: Path) -> None:
    """Docker gives every call a new /tmp tmpfs (§5.2); here /tmp outlives the call, so what
    the adapter uid left there (engine and compile caches, for one) is removed before the next
    call, and a later repetition does not start warm. The same holds for /dev/shm and /var/tmp."""
    if not real_dir(tmp):
        return
    for entry in tmp.iterdir():
        if entry.lstat().st_uid == int(ADAPTER_UID):
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()


def place_read_only(io_dir: Path, ro_mounts: Sequence[tuple[Path, str]], step: str) -> list[Path]:
    """Hosted execution has no bind mount: each recorded copy replaces what lies at its /io
    target (AGENTS.md hard rule 6), so the call reads the harness's copy, never a file an earlier
    call could have changed. Returns the targets placed; a target that is its own source (a
    verify's /io/verifier) is returned as is."""
    placed = []
    for host, target in ro_mounts:
        dst = IoDirs(io_dir).host(target, step)
        if dst.resolve() == host.resolve():
            placed.append(dst)
            continue
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        elif dst.exists():
            dst.chmod(0o700)
            shutil.rmtree(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if real_dir(host):
            shutil.copytree(host, dst)
        else:
            shutil.copyfile(host, dst)
        placed.append(dst)
    return placed


def _traversable(path: Path) -> None:
    """Search permission for others on `path` and each parent that lacks it, so the adapter uid
    reaches what a docker bind mount would have given it."""
    for p in [path.resolve(), *path.resolve().parents]:
        if not p.exists():
            continue
        mode = p.stat().st_mode
        if not mode & stat.S_IXOTH and p.stat().st_uid == os.geteuid():
            try:
                p.chmod(stat.S_IMODE(mode) | stat.S_IXOTH)
            except OSError:  # a protected system directory: the adapter's error will name it
                continue


class HostedRunner(InProcessRunner):
    """§4.6, hosted execution: the provider has started the adapter image and the harness
    runs inside it, so each call runs the image's ENTRYPOINT as a process. CPU binding is the
    scheduler affinity (`taskset`); as root, the call drops to the adapter uid with no
    capabilities, and a fresh copy of each recorded commitment file is placed at its /io path
    before every call, so no call starts from a file an earlier call changed. Not enforced
    here, and recorded as such: the read-only state of those copies (see `_command`), the
    network (`provider`), memory binding and limits, and a read-only root filesystem."""

    def __init__(
        self,
        entrypoint: Sequence[str],
        registry: SchemaRegistry,
        environ: Mapping[str, str],
        clock: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        super().__init__(Path(entrypoint[-1]), registry, env=environ, clock=clock)
        self.argv = list(entrypoint)
        self.tmps: tuple[Path, ...] = SCRATCH_DIRS
        self._placed: list[Path] = []  # read-only targets of the running call

    def _command(
        self,
        subcommand: str,
        io_dir: Path,
        models_dir: Path | None,
        gpu: int | str | None,
        cpuset: str,
        ro_mounts: Sequence[tuple[Path, str]],
    ) -> tuple[list[str], dict[str, str]]:
        targets = place_read_only(io_dir, ro_mounts, subcommand)
        self._placed = [t for t, (h, _) in zip(targets, ro_mounts, strict=True)
                        if t.resolve() != h.resolve()]  # fmt: skip
        give_io_to_adapter(io_dir)
        if os.geteuid() == 0:
            for tmp in self.tmps:
                fresh_tmp(tmp)
        for path in (io_dir, models_dir):  # docker mounts them; here their parents must open
            if path is not None:
                _traversable(path)
        root = os.geteuid() == 0
        # The placed /io copies stay the adapter's: SASH's prove rewrites a prover file in place
        # (systems/sash/entrypoint, audit H-5), and its image is pinned. Making the targets
        # read-only waits for an adapter that stages prover_files elsewhere; the byte metrics
        # come from the commitment record either way.
        for host in (h for h, _ in ro_mounts):
            for path in [host, *host.rglob("*")] if real_dir(host) else [host]:
                if root:
                    os.chown(path, 0, 0, follow_symlinks=False)
                if not path.is_symlink():
                    path.chmod(0o555 if path.is_dir() else 0o444)
        env = {**self.env, "IPROOFS_IO": str(io_dir.resolve()), "CUDA_DEVICE_ORDER": "PCI_BUS_ID",
               "CUDA_VISIBLE_DEVICES": "" if gpu is None or subcommand in NO_GPU_CALLS
               else str(gpu)}  # fmt: skip
        if models_dir is not None and subcommand not in NO_MODEL_CALLS:
            env["IPROOFS_MODELS"] = str(models_dir.resolve())
        drop = [*DROP_TO_ADAPTER] if root else []
        if root:  # docker --user sets HOME from the image's passwd entry, or / without one
            try:
                env["HOME"] = pwd.getpwuid(int(ADAPTER_UID)).pw_dir
            except KeyError:
                env["HOME"] = "/"
        argv = ["taskset", "-c", cpuset, *drop, *self.argv]
        return [*argv, subcommand, "/io/job.json", "/io/out.json"], env

    def _recorded(self, argv: list[str]) -> tuple[str, ...]:
        return ("hosted", *argv)

    def _ended(self) -> None:
        """A docker read-only mount ends with its container: each placed copy goes back to the
        adapter, writable, for a later call that copies this io (a control's state)."""
        placed, self._placed = self._placed, []
        for target in placed:
            for path in [target, *target.rglob("*")] if real_dir(target) else [target]:
                if path.is_symlink() or not path.exists():
                    continue
                if os.geteuid() == 0:
                    os.chown(path, int(ADAPTER_UID), int(ADAPTER_UID))
                path.chmod(0o755 if path.is_dir() else 0o644)
