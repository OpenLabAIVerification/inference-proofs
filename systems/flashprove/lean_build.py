"""Lean's programs for FlashProve 2, built once in a job of their own (an h200x8 for its 184
cores, the GPUs idle) and loaded by the jobs that run the adapter (STANDARD.md §10.5, §11.1).

    lean_build.py build OUT    (lean-build.sh OUT; `hf-job.sh lean-build flashprove` calls it)

Runs inside the FlashProve image, whose /src is upstream's tree at the pin, owned by the run
account (uid 10001). fastest has no listed prover key (run/plans.sums), so the setup plans its own,
and "start.py all plans only with Lean's programs" (run/README.md:145). Upstream builds them with
`python3 run/lean.py build` (run/README.md:152-158): elan, the network, about three hours on 46
cores, 38 GB of memory and 45 GB of disk. Here:

1. the tree must be at the pin, every lean-toolchain must name Lean 4.33.1, and
   lean/lake-manifest.json must pin the Lake packages that PACKAGES names, by commit;
2. Lean 4.33.1 comes from its release archive, checked by sha256, onto PATH (lean, lake, leanc and
   leanchecker; upstream's scripts check `lean --version` against lean-toolchain and look for lake
   on PATH, and need no elan);
3. each Lake package is cloned at its commit where Lake looks for it (lean/.lake/packages, with the
   manifest's URL), so Lake fetches none;
4. upstream's `python3 run/lean.py build` runs unchanged, as the tree's owner, with KL naming the
   folder for the programs (run/lean.py:71). It fetches Mathlib's compiled files by `lake exe cache
   get` itself (run/lean.py:184), over the network;
5. OUT/programs/ receives what later calls read: the programs run/lean.py build copies into KL
   (klv, klq, klb, klt, klo, klr, kle, kld, emit) and its certificates (run/lean.py:192-205), and
   under tree/ what it leaves in the tree at the same path, proved/out/lower (proved/build.sh
   lower, run/lean.py:196-197), which `lean.py keep` runs to lower kept files
   (run/lean.py:25). `run/lean.py build` goes on past a failed lower unless it builds --checked
   (run/lean.py:197), so when it leaves no proved/out/lower the build runs `sh proved/build.sh
   lower` once itself, upstream's own call, and its exit code stops the build there.
   lean-build.json there names the inputs and what `klv note` prints. No
   program may need a library that ldd cannot find or finds under the work folder or the tree,
   since the jobs that load them have neither.

Every upstream call's output goes to this script's stdout, whole. Exit 0 when every file is there;
1 when a step failed; 2 on a wrong call. Standard library only.
"""

import hashlib
import json
import os
import pwd
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

UPSTREAM_COMMIT = "c0b901329435f3060a9b98720529ef1d5575ae69"
TREE = Path("/src")
# Every lean-toolchain at the pin (lean/, lean-spec/, readable/, proved/) names this Lean; the
# release archive and its sha256 as GitHub's release page lists them (leanprover/lean4, v4.33.1).
TOOLCHAIN = "leanprover/lean4:v4.33.1"
LEAN_FOLDERS = ("lean", "lean-spec", "readable", "proved")
LEAN_URL = "https://github.com/leanprover/lean4/releases/download/v4.33.1/lean-4.33.1-linux.tar.zst"
LEAN_SHA256 = "890afd185370f85666025b883914ab4f4b339136f8c96167b69cfb62aecaf235"
LEAN_DIR = "lean-4.33.1-linux"
# Variables tools/check.sh and readable/build.sh refuse, since they would change the build.
# tools/check.sh's logs (build.log, replay.log, axioms.*: lean/tools/check.sh:24, 44, 55, 68), the
# only account of its silent replay; OUT/logs receives them however the build ends.
CHECK_LOGS = Path("lean/.lake/check")
LOG_BYTES = 64 * 2**20
LEAN_STEERING = ("LEAN_PATH", "LEAN_SYSROOT", "LEAN_CC", "LAKE_ARTIFACT_CACHE")


@dataclass(frozen=True)
class Package:
    name: str
    url: str
    rev: str


# lean/lake-manifest.json at the pin (lean-spec, readable and proved share lean/.lake/packages).
PACKAGES = (
    Package("mathlib", "https://github.com/leanprover-community/mathlib4",
            "0df444a360eaa60ab8c11dca51a86af692955474"),
    Package("plausible", "https://github.com/leanprover-community/plausible",
            "b7eb3304aeae834b12dda98993a37f6a41f6f0bb"),
    Package("LeanSearchClient", "https://github.com/leanprover-community/LeanSearchClient",
            "5f4d51b81cbd3f6b32b156bfad9056621a040404"),
    Package("importGraph", "https://github.com/leanprover-community/import-graph",
            "16f02aa7642864af59f1ff0e384a015994db9118"),
    Package("proofwidgets", "https://github.com/leanprover-community/ProofWidgets4",
            "4be2e3d5087eeb272cf5a8853b8f9dd025ef5957"),
    Package("aesop", "https://github.com/leanprover-community/aesop",
            "3448c0bcc5ce01b2d1546e483ec3620e32df3d0e"),
    Package("Qq", "https://github.com/leanprover-community/quote4",
            "92c15be17b7caf78c2ad767ec40f89052d908d81"),
    Package("batteries", "https://github.com/leanprover-community/batteries",
            "4488d40d070b9700d4d5a6aa342f0d40c31b2a2d"),
    Package("Cli", "https://github.com/leanprover/lean4-cli",
            "6130a47896ce867c6a4a55373441e59e565bad0f"),
)  # fmt: skip
PACKAGES_DIR = Path("lean/.lake/packages")
# What run/lean.py build copies into KL (run/lean.py:192-195, 205; TEXT = ("emit",), :77).
PROGRAMS = ("klv", "klq", "klb", "klt", "klo", "klr", "kle", "kld", "emit")
DATA = ("certificates",)
# What it leaves in the tree that later calls run: proved/build.sh lower's copy (proved/build.sh
# lower; run/lean.py:196-197, tools_sum :125-126). OUT/programs/tree/<path> goes to <tree>/<path>.
IN_TREE = (Path("proved/out/lower"),)
TREE_PART = Path("tree")
RECORD = "lean-build.json"
USAGE = "usage: lean_build.py build OUT"


@dataclass(frozen=True)
class Account:
    """The tree's owner, who runs every upstream step (README.md:61; run/lean.py:160-163)."""

    uid: int
    gid: int
    home: Path


def log(*words: object) -> None:
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "lean-build:", *words, flush=True)


def manifest_packages(text: str) -> tuple[Package, ...]:
    """The git packages of a lake-manifest.json, in its order."""
    packages = json.loads(text)["packages"]
    return tuple(Package(p["name"], p["url"], p["rev"]) for p in packages if p["type"] == "git")


def tree_problems(tree: Path, head: str) -> list[str]:
    """Why this tree is not upstream's at the pin with the Lean and Lake packages pinned here."""
    problems = [] if head == UPSTREAM_COMMIT else [f"the tree is at {head}, not {UPSTREAM_COMMIT}"]
    for folder in LEAN_FOLDERS:
        toolchain = (tree / folder / "lean-toolchain").read_text().strip()
        if toolchain != TOOLCHAIN:
            problems.append(f"{folder}/lean-toolchain names {toolchain}, not {TOOLCHAIN}")
    listed = manifest_packages((tree / "lean/lake-manifest.json").read_text())
    if listed != PACKAGES:
        problems.append(f"lean/lake-manifest.json pins {listed}, not {PACKAGES}")
    return problems


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def as_account(argv: Sequence[str], account: Account, euid: int) -> list[str]:
    """The command as the account: root drops to it, as the harness drops to the adapter uid."""
    if euid != 0 or account.uid == 0:
        return [*argv]
    return ["setpriv", f"--reuid={account.uid}", f"--regid={account.gid}", "--clear-groups",
            "--", *argv]  # fmt: skip


def upstream_env(base: Mapping[str, str], account: Account, work: Path) -> dict[str, str]:
    """The environment of every upstream step: the account's home, the cache and KL under the
    work folder, Lean's release first on PATH and its lib/lean first on LD_LIBRARY_PATH, and
    none of the variables upstream refuses.

    LD_LIBRARY_PATH: readable/build.sh links out/read/native.so with leanc -shared, which needs
    libLake_shared.so, and HiddenSets load it (--load-dynlib, readable/lakefile.toml:91). Lake
    sets only LEAN_PATH for the lean it starts, and native.so carries no RUNPATH, so the loader
    finds that library only on LD_LIBRARY_PATH; without it the 32-core build of 2026-12-19 (job
    6b25f042) failed there ("error loading library, libLake_shared.so"). `lake env` gives the
    same first entry. The folder is the pinned release's, sha256-checked (LEAN_SHA256)."""
    env = {k: v for k, v in base.items() if k not in LEAN_STEERING}
    path = f"{work / LEAN_DIR / 'bin'}:{base.get('PATH', '/usr/bin:/bin')}"
    first = str(work / LEAN_DIR / "lib/lean")
    libraries = ":".join([first, *filter(None, [base.get("LD_LIBRARY_PATH")])])
    return env | {"HOME": str(account.home), "XDG_CACHE_HOME": str(work / "cache"),
                  "KL": str(work / "kl"), "PATH": path, "LD_LIBRARY_PATH": libraries}  # fmt: skip


def lowered(step: "Step", tree: Path) -> None:
    """proved/out/lower, which `run/lean.py build` makes by `sh proved/build.sh lower` and
    does not stop without (run/lean.py:196-197): when it is missing, that call once more, as the
    tree's owner, whose failure stops the build with its exit code."""
    if all((tree / path).is_file() for path in IN_TREE):
        return
    log("run/lean.py build left no proved/out/lower: sh proved/build.sh lower")
    step.run(["sh", "proved/build.sh", "lower"], tree)


def collected(kl: Path, tree: Path, out: Path) -> list[str]:
    """Copies what later calls read into out (programs 0755, data 0644); the names missing."""
    wanted = [(kl / name, out / name, 0o755) for name in PROGRAMS]
    wanted += [(kl / name, out / name, 0o644) for name in DATA]
    wanted += [(tree / path, out / TREE_PART / path, 0o755) for path in IN_TREE]
    missing = [str(source) for source, _, _ in wanted if not source.is_file()]
    if missing:
        return missing
    for source, target, mode in wanted:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(mode)
    return []


def linked_problems(program: str, ldd: str, places: Sequence[Path]) -> list[str]:
    """What ties a program to this build's machine: a library ldd cannot find, or one that it
    finds under the work folder or the tree, which the jobs that load the program lack."""
    return [f"{program}: {line.strip()}" for line in ldd.splitlines()
            if "not found" in line or any(str(place) in line for place in places)]  # fmt: skip


def record(note: str, lean_version: str) -> dict[str, object]:
    """What lean-build.json says: the inputs by pin, and the build `klv note` names."""
    return {
        "upstream_commit": UPSTREAM_COMMIT,
        "toolchain": TOOLCHAIN,
        "lean": {"url": LEAN_URL, "sha256": LEAN_SHA256, "version": lean_version},
        "packages": [{"name": p.name, "url": p.url, "rev": p.rev} for p in PACKAGES],
        "klv_note": note,
        "files": [*PROGRAMS, *DATA, *(str(TREE_PART / p) for p in IN_TREE)],
    }


class Stop(Exception):
    """A step that failed: its message is logged, and the build ends with the code."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


class Step:
    """Upstream and helper commands, as the account, their output on this stdout."""

    def __init__(self, account: Account, env: Mapping[str, str]) -> None:
        self.account, self.env = account, dict(env)

    def run(self, argv: Sequence[str], cwd: Path) -> None:
        log("run", " ".join(argv), "in", cwd)
        began = time.monotonic()
        command = as_account(argv, self.account, os.geteuid())
        code = subprocess.run(command, cwd=cwd, env=self.env, check=False).returncode
        log(f"exit {code} after {time.monotonic() - began:.0f} s:", argv[0])
        if code:
            raise Stop(f"{' '.join(argv)} ended with exit {code}")

    def said(self, argv: Sequence[str], cwd: Path) -> str:
        """The command's stdout, stripped; a failure stops the build."""
        code, out, err = self.answer(argv, cwd)
        if code:
            raise Stop(f"{' '.join(argv)} ended with exit {code}: {err}")
        return out

    def answer(self, argv: Sequence[str], cwd: Path) -> tuple[int, str, str]:
        command = as_account(argv, self.account, os.geteuid())
        done = subprocess.run(command, cwd=cwd, env=self.env, capture_output=True, text=True,
                              check=False)  # fmt: skip
        return done.returncode, done.stdout.strip(), done.stderr.strip()


def libraries(step: Step, program: Path) -> str:
    """ldd's lines for a program; none for a static one."""
    code, out, err = step.answer(["ldd", str(program)], program.parent)
    if code and "not a dynamic executable" not in out + err:
        raise Stop(f"ldd {program} ended with exit {code}: {err}")
    return "" if code else out


def owner(tree: Path) -> Account:
    uid = tree.stat().st_uid
    entry = pwd.getpwuid(uid)
    return Account(uid, entry.pw_gid, Path(entry.pw_dir))


def made_folder(path: Path, account: Account) -> Path:
    path.mkdir(mode=0o755, parents=True)
    if os.geteuid() == 0:
        os.chown(path, account.uid, account.gid)
    return path


def fetch_lean(step: Step, work: Path) -> None:
    archive = work / Path(LEAN_URL).name
    step.run(["curl", "-fsSL", "--retry", "3", "-o", str(archive), LEAN_URL], work)
    if (got := sha256(archive)) != LEAN_SHA256:
        raise Stop(f"{archive.name}: sha256 {got}, not {LEAN_SHA256}")
    step.run(["tar", "--zstd", "-xf", str(archive), "-C", str(work)], work)
    archive.unlink()


def clone(step: Step, package: Package, packages: Path) -> None:
    """One Lake package at its commit, with the manifest's URL as origin (Lake then fetches
    nothing: it finds the commit it wants checked out)."""
    folder = packages / package.name
    step.run(["git", "init", "-q", str(folder)], packages)
    step.run(["git", "-C", str(folder), "remote", "add", "origin", package.url], packages)
    step.run(["git", "-C", str(folder), "fetch", "-q", "--depth", "1", "origin", package.rev],
             packages)  # fmt: skip
    step.run(["git", "-C", str(folder), "checkout", "-q", "--detach", "FETCH_HEAD"], packages)
    head = step.said(["git", "-C", str(folder), "rev-parse", "HEAD"], packages)
    if head != package.rev:
        raise Stop(f"{package.name}: HEAD {head}, not {package.rev}")


def started(out: Path, tree: Path, account: Account) -> Step:
    """The work folder, fresh, and the checks of the tree before anything is fetched."""
    if not out.is_dir() or any(out.iterdir()):
        raise Stop(f"{out} must be an empty folder", code=2)
    work = account.home / "lean-build"
    if work.exists() or (tree / PACKAGES_DIR).exists():
        raise Stop(f"{work} or {tree / PACKAGES_DIR} is there: this build starts from the image")
    step = Step(account, upstream_env(os.environ, account, made_folder(work, account)))
    head = step.said(["git", "-C", str(tree), "rev-parse", "HEAD"], tree)
    if problems := tree_problems(tree, head):
        raise Stop("; ".join(problems))
    return step


def build(out: Path, tree: Path = TREE) -> None:
    account = owner(tree)
    step = started(out, tree, account)
    work = account.home / "lean-build"
    fetch_lean(step, work)
    lean_version = step.said(["lean", "--version"], tree)
    log(lean_version, "|", step.said(["lake", "--version"], tree))
    step.run(["mkdir", "-p", str(tree / PACKAGES_DIR)], tree)
    for package in PACKAGES:
        clone(step, package, tree / PACKAGES_DIR)
    step.run(["python3", "run/lean.py", "build"], tree)
    lowered(step, tree)
    note = step.said([str(work / "kl/klv"), "note"], tree)
    log(f"klv note: {note}")
    programs = made_folder(out / "programs", account)
    if missing := collected(work / "kl", tree, programs):
        raise Stop(f"missing: {' '.join(missing)}")
    runs = sorted(p for p in programs.rglob("*") if p.stat().st_mode & 0o111 and p.is_file())
    places = (work, tree)
    linked = [p for path in runs for p in linked_problems(path.name, libraries(step, path), places)]
    if linked:
        raise Stop("; ".join(linked))
    (programs / RECORD).write_text(json.dumps(record(note, lean_version), indent=1) + "\n")
    for path in sorted(p for p in programs.rglob("*") if p.is_file()):
        log(sha256(path), path.relative_to(programs))


def kept_logs(tree: Path, out: Path) -> list[str]:
    """Copies tools/check.sh's logs, each up to LOG_BYTES, into out/logs; the names copied."""
    found = sorted(p for p in (tree / CHECK_LOGS).glob("*") if p.is_file() and not p.is_symlink())
    kept = [p for p in found if p.stat().st_size <= LOG_BYTES]
    if kept:
        (out / "logs").mkdir(exist_ok=True)
    for path in kept:
        shutil.copyfile(path, out / "logs" / path.name)
    return [p.name for p in kept]


def stopped(signum: int, _frame: object) -> None:
    """The job's time limit (timeout's SIGTERM): exit through the logs' copy."""
    raise Stop(f"stopped by signal {signum}", code=124)


def main(argv: Sequence[str], tree: Path = TREE) -> int:
    if len(argv) != 2 or argv[0] != "build":
        print(USAGE, file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, stopped)
    out = Path(argv[1])
    try:
        build(out, tree)
    except Stop as stop:
        log(stop)
        return stop.code
    finally:
        if out.is_dir():
            log("logs kept:", " ".join(kept_logs(tree, out)) or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
