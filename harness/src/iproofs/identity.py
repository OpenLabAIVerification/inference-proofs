"""The prover identity: the key every stored output is reused by (STANDARD.md §11.1, §11.2).

One key is a canonical object, its digest `sha256:` of its canonical bytes:

- the fixed fields `upstream_commit`, `base` (the prover base image, `<repository>@sha256:<hex>`),
  `model_digest` and `shape` (the request shape);
- `calls`: per subcommand, the command-log lines of the upstream calls it ran, each reduced by
  `call_key`: argv with the arguments the adapter marks as carrying a prompt or a request id
  (`request_args`) and every token naming the run replaced by placeholders, the environment the
  adapter set (secrets left out by name, a device mask by its device count), the GPUs the
  harness gave the call, and the input files by sha256;
- `setup`: the identity digest of the stored setup a session loaded, only where that setup is
  not deterministic (§11.2).

Recorded and never keyed: the image ref, the adapter commit and dirty flag, the harness commit
and this repository's commit. A setup keys on its `setup` and `commit` calls; a session on its
`commit` and `prove` calls (§11.1).

A record made before STANDARD.md has no log of keyed calls (§11.4): it is keyed on its upstream
commit, the image it ran (read as its base), its model digest and its workload file, which
fixes the request shape, and matches only records keyed the same way (`legacy_digest`).
"""

import hashlib
import re
from collections.abc import Mapping, Sequence

from iproofs.adapter import PROVIDER_ENV
from iproofs.serialize import dumps

FIXED = ("upstream_commit", "base", "model_digest", "shape")
SESSION_CALLS = ("commit", "prove")
SETUP_CALLS = ("setup", "commit")
LEGACY = "legacy:"
REQUEST, RUN = "<request>", "<run>"
STAGING = re.compile(r"\.staging-|\.reverify-staging")
DEVICE_MASKS = ("CUDA_VISIBLE_DEVICES",)


def _digest(obj: Mapping[str, object]) -> str:
    return "sha256:" + hashlib.sha256(dumps(obj)).hexdigest()


def _run_token(token: str, run_id: str) -> bool:
    return (bool(run_id) and run_id in token) or bool(STAGING.search(token))


def _devices(mask: str) -> int:
    return len([d for d in mask.split(",") if d.strip()])


def call_key(line: Mapping[str, object], run_id: str) -> dict[str, object]:
    """What one command-log line contributes to a key (§11.1)."""
    argv = line.get("argv")
    marked = line.get("request_args")
    marked = {i for i in marked if isinstance(i, int)} if isinstance(marked, list) else set()
    args = [
        REQUEST if i in marked else RUN if _run_token(str(a), run_id) else str(a)
        for i, a in enumerate(argv if isinstance(argv, list) else [])
    ]
    cwd = line.get("cwd")
    env = line.get("env")
    kept = {
        str(k): _devices(str(v)) if k in DEVICE_MASKS else str(v)
        for k, v in (env.items() if isinstance(env, Mapping) else ())
        if not PROVIDER_ENV.search(str(k))
    }
    inputs = line.get("inputs")
    return {
        "argv": args,
        "cwd": RUN if isinstance(cwd, str) and _run_token(cwd, run_id) else cwd,
        "env": kept,
        "devices": line.get("devices"),
        "inputs": dict(inputs) if isinstance(inputs, Mapping) else {},
    }


def key(
    fixed: Mapping[str, object],
    lines: Sequence[Mapping[str, object]],
    calls: Sequence[str],
    run_id: str,
    setup: str | None = None,
) -> dict[str, object]:
    """The identity key of one output: the fixed fields, the reduced lines of `calls` (each
    line names its subcommand, `sub`), and `setup` when given; with its digest."""
    body: dict[str, object] = {k: fixed[k] for k in FIXED}
    body["calls"] = {
        sub: [call_key(line, run_id) for line in lines if line.get("sub") == sub] for sub in calls
    }
    if setup is not None:
        body["setup"] = setup
    return {**body, "digest": _digest(body)}


def _legacy_fixed(doc: Mapping[str, object]) -> dict[str, object]:
    system = doc.get("system")
    system = system if isinstance(system, Mapping) else {}
    upstream = system.get("upstream")
    image = system.get("image")
    workload = doc.get("workload")
    workload = workload if isinstance(workload, Mapping) else {}
    model = workload.get("model")
    return {
        "upstream_commit": upstream.get("commit") if isinstance(upstream, Mapping) else None,
        "base": image.get("ref") if isinstance(image, Mapping) else None,
        "model_digest": model.get("digest") if isinstance(model, Mapping) else None,
        "shape": workload.get("shape"),
        "workload_file": workload.get("file_digest"),
    }


def legacy_digest(doc: Mapping[str, object]) -> str:
    """The key of a manifest or setup record made before STANDARD.md (§11.4): its upstream
    commit, the image it ran read as its base, its model digest and its workload file."""
    found = _legacy_fixed(doc)
    body = {k: found[k] for k in ("upstream_commit", "base", "model_digest", "workload_file")}
    return LEGACY + _digest(body)


def fixed_of(doc: Mapping[str, object]) -> dict[str, object]:
    """The fixed fields of a manifest or setup record: its `identity`'s, or for a record made
    before STANDARD.md, read from its system and workload blocks."""
    found = doc.get("identity")
    if isinstance(found, Mapping):
        return {k: found.get(k) for k in FIXED}
    legacy = _legacy_fixed(doc)
    return {k: legacy[k] for k in FIXED}


def of_run(doc: Mapping[str, object]) -> str:
    """The identity digest of a stored session or setup record."""
    found = doc.get("identity")
    if isinstance(found, Mapping) and isinstance(found.get("digest"), str):
        return str(found["digest"])
    return legacy_digest(doc)


def base_of(doc: Mapping[str, object]) -> str | None:
    """The prover base a record ran over (legacy: the image it ran)."""
    base = fixed_of(doc)["base"]
    return base if isinstance(base, str) else None
