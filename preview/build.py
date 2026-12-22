"""The data of the site, from the development sessions of the release after v1.0, built in a copy
of the tree.

  uv run python preview/build.py OUT [--tree PATH] [--data DIR] [--note none|preview]

`preview/sash/` holds three SASH development sessions that load one setup (slot-1 to slot-3, each
a run directory as its job wrote it, the 2026-11-27 campaign on the frozen setup: slot-1 carries
the merged control suite, every slot its CPU re-verify) and that setup's record. They are not
results: no release counts them, and nothing here is copied into `results/` (v1.0's slots are
filled, STANDARD.md §5.1).

`preview/zkvm-inference/2026-12-16/` holds zkvm-inference's three sessions on the GPT-2 rung (the
jobs at upstream cc176ff: slot-1 carries the merged control suite, every slot its CPU re-verify;
the 2026-12-04 sessions at the previous pin stay archived in `preview/zkvm-inference/` and are not
imported; `preview/probes/` holds probe records, which nothing here imports),
`preview/deepprove/2026-12-15/` DeepProve's three sessions on that rung (the
2026-12-15 jobs at upstream f79de43: slot-1 carries the merged control suite, every slot its CPU
re-verify) and the setup record they loaded (the 2026-12-08 sessions at the previous pin stay
archived in `preview/deepprove/` and are not imported), and `preview/ref-serve/` the rung's
serving ladder run. `preview/flashprove/2026-12-20/` holds FlashProve 2's three sessions on the
Maverick rung (slot-1 to slot-3, each with its CPU re-verify; slot 3's verifier accepted 118 of
its 120 replies, §5.1) and the setup record they loaded (made in place, §10.5). Each is a run
directory as its job wrote it, without the proof bytes.
`preview/fidelity/gpt-2/` holds the rung's fidelity run (the reference's replies, the controls'
and the KL logs, §7).
`preview/top-token/<rung>/` holds the rung's top-token scores (`iproofs top-token run`, GPT-2's
on the CPU reference image, the 8B's and Maverick's in their rung jobs: the reference's top
token at each position of each control's and row's own replies, §7.4).
`preview/proof-build/<system>/proof-build.json` holds our build of a system's named theorem at
the commit it pins today (`iproofs proof-build record --out`, §8.5).
`preview/teacher-forced/gpt-2/` and `preview/teacher-forced-cpu/gpt-2/` hold the passes of the
definition §7.4 replaced (the controls' engines on the reference reply, on the CUDA and the CPU
build), read by nothing here.

1. Copies the tree (PATH, default this repository) to OUT/tree, excluding dependencies,
   caches, site build and browser test output, and other Git worktrees nested in the checkout.
2. There, removes the SASH sessions of results/v1.0/sash and puts the three development sessions
   in their place, one per manifest slot. They share one run id, so each is renamed
   `<stem>-<slot>` (its directory, and `run_id` in run.json, manifest.json and each
   reverify*/reverify.json; nothing else in a record changes). The setup record goes to
   results/v1.0/sash/_setups/<setup id>/setup.json, byte for byte, so the digest the sessions
   recorded still matches. The runs of `preview/ref-serve`, `preview/zkvm-inference` and
   `preview/deepprove` at the upstream commit a version of their system pins (§9) go in by
   `iproofs results import`, in the order of their paths, and the setup record each loaded beside
   them the same way. Each rung directory of
   `preview/fidelity` is copied to results/v1.0/fidelity/; the board scores the sessions now in
   the copy against it when it is built (§7.2, §7.3). Each rung directory of
   `preview/top-token` goes to results/v1.0/top-token/, where the board and
   `iproofs top-token report` read it (§7.4). Each `preview/proof-build/<system>/proof-build.json`,
   like the release's own, goes to results/v1.0/proof-build/<version>/, the version of the prover
   pinned at the record's commit (§8.5, §9).
3. Builds the board (`iproofs release board v1.0 --standard COMMIT`, the checkout's last commit of
   STANDARD.md, written to OUT/tree/releases/v1.0/board.json), prints each row's figures of §4.2
   as the board stores them and the figures an incomplete row lacks, and writes the site's data
   from it (`iproofs site data`) into DIR, default this checkout's web/app/data: the committed copy
   the site is built from.

Nothing else outside OUT changes. The copy is still labelled v1.0: this is a rule and its figures
on records that are not a release's. Each check shows what ran.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from iproofs.proof_build import commit_of
from iproofs.versions import pin, versions

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SKIP = (".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache",
        ".ruff_cache", ".hypothesis")  # fmt: skip
SASH = "results/v1.0/sash"
FIGURES = ("total_multiple", "proving_multiple", "held_seconds_per_reply",
           "generation_seconds_per_reply", "proving_seconds_per_reply", "one_time_seconds",
           "one_time_mark_replies", "proved_tokens_per_second",
           "verify_seconds_per_reply")  # fmt: skip


def copy_tree(src: Path, tree: Path) -> None:
    excluded = {
        src / "web/app/dist",
        *(src / "web/app/e2e" / name for name in (".out", ".refs", ".report", ".lab")),
    }
    if (src / ".git").exists():
        worktrees = subprocess.check_output(
            ["git", "-C", str(src), "worktree", "list", "--porcelain", "-z"]
        )
        excluded.update(
            Path(os.fsdecode(field.removeprefix(b"worktree ")))
            for field in worktrees.split(b"\0")
            if field.startswith(b"worktree ")
        )

    def ignore(directory: str, names: list[str]) -> set[str]:
        parent = Path(directory)
        return {name for name in names if name in SKIP or parent / name in excluded}

    shutil.copytree(src, tree, ignore=ignore, symlinks=True)


def place_sessions(tree: Path) -> list[str]:
    where = tree / SASH
    for d in sorted(where.iterdir()):
        if d.is_dir() and (d / "run.json").is_file():
            shutil.rmtree(d)
    ids = []
    for src in sorted((HERE / "sash").glob("slot-*")):
        run = json.loads((src / "run.json").read_text())
        manifest = json.loads((src / "manifest.json").read_text())
        run_id = re.sub(r"-\d+$", f"-{manifest['session']['slot']}", run["run_id"])
        dst = where / run_id
        shutil.copytree(src, dst)
        # every record of the session that names its run id: the run, its manifest, and the
        # re-verify of its proofs (§6.4 reads a re-verify only under the session's own id)
        old = json.dumps(run["run_id"])
        made = [f"{d.name}/reverify.json" for d in sorted(dst.glob("reverify*"))]
        for name in ("run.json", "manifest.json", *made):
            if not (dst / name).is_file():
                continue
            text = (dst / name).read_text()
            if text.count(f'"run_id": {old}') != 1:
                sys.exit(f"{src / name}: run_id is not written once")
            (dst / name).write_text(text.replace(f'"run_id": {old}', f'"run_id": "{run_id}"'))
        ids.append(run_id)
        setup_id = run["setup"]["setup_id"]
        record = where / "_setups" / setup_id / "setup.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / "sash" / "setup" / "setup.json", record)
    return ids


def copy_proof_builds(tree: Path) -> list[str]:
    """The proof-build records, the release's own and preview/proof-build's, each in the copy's
    results/v1.0/proof-build/<system>/, byte for byte, where <system> is the version of the prover
    (§9) pinned at the commit the record names; one at no version's pin keeps the prover's name.
    Of two at one pin, preview's replaces the release's. Returns the systems."""
    folder = tree / "results" / "v1.0" / "proof-build"
    placed = {}
    for src in (*sorted(folder.glob("*/proof-build.json")),
                *sorted((HERE / "proof-build").glob("*/proof-build.json"))):  # fmt: skip
        prover, raw = src.parent.name, src.read_bytes()
        at = commit_of(json.loads(raw))
        placed[next((s for s in versions(REPO, prover) if pin(REPO, s) == at), prover)] = raw
    for system, raw in placed.items():
        dst = folder / system / "proof-build.json"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
    return sorted(placed)


IMPORTED = ("ref-serve", "zkvm-inference", "deepprove", "flashprove")


def import_runs(tree: Path, iproofs: Any) -> list[str]:
    """Each run directory under preview/ref-serve, preview/zkvm-inference and preview/deepprove
    whose manifest names the upstream commit a version of the system pins (§9), into the copy's
    results/v1.0 under the next free run id (`iproofs results import`, in the order of their
    paths: slot-1 to slot-3 take -1 to -3). A run at an earlier pin stays archived where it is
    and counts nowhere (STANDARD.md §11.3). The setup record each imported run loaded (a
    setup/setup.json beside the system's runs) goes to
    results/v1.0/<system>/_setups/<setup id>/setup.json byte for byte, so the digest the
    sessions recorded still matches."""
    done = []
    for system in IMPORTED:
        here = HERE / system
        setups = {json.loads(p.read_text())["setup_id"]: p for p in here.rglob("setup/setup.json")}
        loaded: set[str] = set()
        pins = {pin(REPO, s) for s in versions(REPO, system)}
        for src in sorted(p.parent for p in here.rglob("run.json")):
            manifest = json.loads((src / "manifest.json").read_text())
            if (manifest["system"].get("upstream") or {}).get("commit") not in pins:
                continue
            iproofs("results", "import", str(src), "--results", str(tree / "results"))
            done.append(f"{system}/{src.relative_to(here)}")
            setup = json.loads((src / "run.json").read_text()).get("setup")
            if setup is not None:
                loaded.add(setup["setup_id"])
        for setup_id in sorted(loaded):
            if setup_id not in setups:
                sys.exit(f"{here}: no setup/setup.json for {setup_id}")
            record = tree / "results" / "v1.0" / system / "_setups" / setup_id / "setup.json"
            record.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(setups[setup_id], record)
            done.append(f"{system}/{setups[setup_id].parent.relative_to(here)}")
    return done


def copy_fidelity(tree: Path) -> list[str]:
    """Each rung of preview/fidelity: its run records into the copy's results/v1.0/fidelity,
    which the board scores the copy's sessions against (§7.2, §7.3)."""
    done = []
    for src in sorted(p for p in (HERE / "fidelity").iterdir() if p.is_dir()):
        shutil.copytree(src, tree / "results" / "v1.0" / "fidelity" / src.name)
        done.append(src.name)
    return done


def copy_top_token(tree: Path) -> list[str]:
    """Each rung of preview/top-token: its runs and scores into the copy's
    results/v1.0/top-token (§7.4)."""
    done = []
    for src in sorted(p for p in (HERE / "top-token").iterdir() if p.is_dir()):
        shutil.copytree(src, tree / "results" / "v1.0" / "top-token" / src.name)
        done.append(src.name)
    return done


def summary(board: dict) -> None:  # type: ignore[type-arg]
    print(f"board: STANDARD.md at {board['standard']}")
    for rung in board["rungs"]:
        for row in rung["rows"]:
            print(f"  {rung['id']} {row['system']}: {len(row['sessions'])} sessions, position "
                  f"{row['position']}")  # fmt: skip
            for gap in row["incomplete"]:
                print(f"    incomplete: #{gap['figure']} {gap['name']}: {gap['reason']}")
            for key in FIGURES:
                q = row.get(key) or {}
                stats = q.get("stats") or {}
                spread = (f" ({stats['min']:.6g} to {stats['max']:.6g}, n = {stats['n']})"
                          if stats.get("min") is not None else "")  # fmt: skip
                print(f"    {key}: {q.get('value')!r} {q.get('unit', '')}{spread}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="a directory this script may delete and rewrite")
    ap.add_argument("--tree", type=Path, default=HERE.parent,
                    help="the checkout to copy (default: this one); the code that runs is this "
                         "environment's iproofs")  # fmt: skip
    ap.add_argument("--data", type=Path, default=None,
                    help="where the data goes (default: the checkout's web/app/data)")  # fmt: skip
    ap.add_argument("--note", choices=("none", "preview"), default="none",
                    help="what the site prints about its data (site data --note)")  # fmt: skip
    a = ap.parse_args()
    out, src = a.out.resolve(), a.tree.resolve()
    if out == src or src in out.parents or out in src.parents:
        sys.exit("OUT must lie outside the tree it copies")
    data = (a.data or src / "web" / "app" / "data").resolve()
    tree = out / "tree"
    if tree.exists():
        shutil.rmtree(tree)
    copy_tree(src, tree)
    print("SASH sessions placed:", ", ".join(place_sessions(tree)))

    # the checkout's own code, the iproofs of this interpreter's environment (`uv run python
    # preview/build.py`, or a job's installed harness), run from the copy
    command = str(Path(sys.executable).with_name("iproofs"))

    def iproofs(*args: str) -> None:
        subprocess.run([command, *args], cwd=tree, check=True)

    print("runs imported:", ", ".join(import_runs(tree, iproofs)))
    print("fidelity runs copied:", ", ".join(copy_fidelity(tree)))
    print("top-token runs copied:", ", ".join(copy_top_token(tree)))
    print("proof builds copied:", ", ".join(copy_proof_builds(tree)))
    standard = subprocess.check_output(
        ["git", "-C", str(src), "log", "-1", "--format=%H", "--", "STANDARD.md"], text=True
    ).strip()
    iproofs("release", "board", "v1.0", "--standard", standard)
    board = tree / "releases" / "v1.0" / "board.json"
    summary(json.loads(board.read_text()))
    iproofs("site", "data", "--board", str(board), "--out", str(data), "--note", a.note)
    print(f"site data: {data}")


if __name__ == "__main__":
    main()
