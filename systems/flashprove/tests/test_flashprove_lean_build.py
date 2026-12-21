"""lean_build.py on CPU: the pins it checks a tree against, what it collects for the store, and
the account and environment of its upstream steps."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

SYSTEM = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def lb() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lean_build", SYSTEM / "lean_build.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest(lb: ModuleType, revs: dict[str, str]) -> str:
    """A lake-manifest.json in Lake's form, with a path package Lake would not clone."""
    packages = [{"type": "git", "name": p.name, "url": p.url, "rev": revs.get(p.name, p.rev),
                 "inputRev": "main", "inherited": True} for p in lb.PACKAGES]  # fmt: skip
    packages.append({"type": "path", "name": "local", "dir": "../x"})
    return json.dumps({"version": "1.2.0", "packagesDir": ".lake/packages", "packages": packages})


def tree(lb: ModuleType, root: Path, toolchain: str, revs: dict[str, str]) -> Path:
    for folder in lb.LEAN_FOLDERS:
        (root / folder).mkdir(parents=True)
        (root / folder / "lean-toolchain").write_text(toolchain + "\n")
    (root / "lean/lake-manifest.json").write_text(manifest(lb, revs))
    return root


def test_the_pinned_tree_passes(lb: ModuleType, tmp_path: Path) -> None:
    root = tree(lb, tmp_path, "leanprover/lean4:v4.33.1", {})
    assert lb.tree_problems(root, "c0b901329435f3060a9b98720529ef1d5575ae69") == []
    assert [p.name for p in lb.manifest_packages(manifest(lb, {}))] == [
        "mathlib", "plausible", "LeanSearchClient", "importGraph", "proofwidgets", "aesop", "Qq",
        "batteries", "Cli"]  # fmt: skip


def test_each_moved_pin_is_a_problem(lb: ModuleType, tmp_path: Path) -> None:
    root = tree(lb, tmp_path, "leanprover/lean4:v4.34.0", {"aesop": "0" * 40})
    problems = lb.tree_problems(root, "9e2bdd8ff5bf9c62f18263d7dac189b0400b260c")
    assert len(problems) == 1 + len(lb.LEAN_FOLDERS) + 1


def test_collected_copies_programs_data_and_tree_files(lb: ModuleType, tmp_path: Path) -> None:
    kl, src, out = tmp_path / "kl", tmp_path / "src", tmp_path / "out"
    kl.mkdir()
    for name in (*lb.PROGRAMS, *lb.DATA):
        (kl / name).write_bytes(name.encode())
    (src / "proved/out").mkdir(parents=True)
    (src / "proved/out/lower").write_bytes(b"lower")
    assert lb.collected(kl, src, out) == []
    assert sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()) == sorted(
        [*lb.PROGRAMS, *lb.DATA, "tree/proved/out/lower"])  # fmt: skip
    assert (out / "klv").read_bytes() == b"klv"
    assert (out / "klv").stat().st_mode & 0o777 == 0o755
    assert (out / "certificates").stat().st_mode & 0o777 == 0o644
    assert (out / "tree/proved/out/lower").read_bytes() == b"lower"


def test_collected_with_a_program_missing_copies_nothing(lb: ModuleType, tmp_path: Path) -> None:
    kl, src, out = tmp_path / "kl", tmp_path / "src", tmp_path / "out"
    kl.mkdir()
    for name in (*lb.PROGRAMS[1:], *lb.DATA):
        (kl / name).write_bytes(b"x")
    (src / "proved/out").mkdir(parents=True)
    (src / "proved/out/lower").write_bytes(b"lower")
    assert lb.collected(kl, src, out) == [str(kl / "klv")]
    assert not out.exists()


def test_root_drops_to_the_trees_owner(lb: ModuleType) -> None:
    account = lb.Account(10001, 10001, Path("/opt/flashprove-home"))
    assert lb.as_account(["lake"], account, euid=0) == [
        "setpriv", "--reuid=10001", "--regid=10001", "--clear-groups", "--", "lake"]  # fmt: skip
    assert lb.as_account(["lake"], account, euid=10001) == ["lake"]


def test_upstream_env(lb: ModuleType) -> None:
    account = lb.Account(10001, 10001, Path("/opt/flashprove-home"))
    work = Path("/opt/flashprove-home/lean-build")
    env = lb.upstream_env({"PATH": "/usr/bin", "LEAN_PATH": "/x", "TERM": "dumb"}, account, work)
    lib = "/opt/flashprove-home/lean-build/lean-4.33.1-linux/lib/lean"
    assert env == {"PATH": "/opt/flashprove-home/lean-build/lean-4.33.1-linux/bin:/usr/bin",
                   "TERM": "dumb", "HOME": "/opt/flashprove-home",
                   "XDG_CACHE_HOME": "/opt/flashprove-home/lean-build/cache",
                   "KL": "/opt/flashprove-home/lean-build/kl",
                   "LD_LIBRARY_PATH": lib}  # fmt: skip
    env = lb.upstream_env({"LD_LIBRARY_PATH": "/usr/local/cuda/lib64"}, account, work)
    assert env["LD_LIBRARY_PATH"] == f"{lib}:/usr/local/cuda/lib64"


def test_a_used_out_folder_is_a_wrong_call(lb: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out/old").write_text("x")
    account = lb.Account(10001, 10001, tmp_path / "home")
    with pytest.raises(lb.Stop) as stop:
        lb.started(tmp_path / "out", tmp_path / "src", account)
    assert stop.value.code == 2
    assert lb.main(["build"]) == 2


def test_a_library_of_the_build_ties_a_program_to_it(lb: ModuleType) -> None:
    work, src = Path("/opt/flashprove-home/lean-build"), Path("/src")
    ldd = ("\tlinux-vdso.so.1 (0x00007ffd)\n"
           "\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f00)\n")  # fmt: skip
    assert lb.linked_problems("klv", ldd, (work, src)) == []
    tied = ldd + ("\tlibleanshared.so => /opt/flashprove-home/lean-build/lean-4.33.1-linux/lib/"
                  "lean/libleanshared.so (0x00007f01)\n\tlibgmp.so.10 => not found\n")  # fmt: skip
    assert len(lb.linked_problems("klv", tied, (work, src))) == 2


class Steps:
    """A Step double: records each call; `fails` makes every call end with exit 1."""

    def __init__(self, lb: ModuleType, fails: bool) -> None:
        self.lb, self.fails = lb, fails
        self.calls: list[tuple[list[str], Path]] = []

    def run(self, argv: list[str], cwd: Path) -> None:
        self.calls.append((argv, cwd))
        if self.fails:
            raise self.lb.Stop(f"{' '.join(argv)} ended with exit 1")


def test_a_missing_lower_is_built_once_by_upstreams_call(lb: ModuleType, tmp_path: Path) -> None:
    """run/lean.py build goes on past a failed lower (run/lean.py:197): the build then calls
    `sh proved/build.sh lower` itself, and its failure stops the build before any collection."""
    done = Steps(lb, fails=False)
    (tmp_path / "proved/out").mkdir(parents=True)
    (tmp_path / "proved/out/lower").write_bytes(b"lower")
    lb.lowered(done, tmp_path)
    assert done.calls == []
    (tmp_path / "proved/out/lower").unlink()
    lb.lowered(done, tmp_path)
    assert done.calls == [(["sh", "proved/build.sh", "lower"], tmp_path)]
    failing = Steps(lb, fails=True)
    with pytest.raises(lb.Stop) as stop:
        lb.lowered(failing, tmp_path)
    assert stop.value.code == 1


def test_check_logs_are_kept_and_a_stop_exits_124(lb: ModuleType, tmp_path: Path) -> None:
    """tools/check.sh's logs reach OUT/logs (none past LOG_BYTES, no link); the job's SIGTERM
    becomes a Stop with timeout's exit code."""
    check = tmp_path / "tree" / lb.CHECK_LOGS
    check.mkdir(parents=True)
    (check / "replay.log").write_text("replayed KL.Open\n")
    (check / "build.log").write_text("built\n")
    (check / "huge.log").write_bytes(b"x" * (lb.LOG_BYTES + 1))
    (check / "link.log").symlink_to(check / "build.log")
    out = tmp_path / "out"
    out.mkdir()
    assert lb.kept_logs(tmp_path / "tree", out) == ["build.log", "replay.log"]
    assert (out / "logs/replay.log").read_text() == "replayed KL.Open\n"
    assert lb.kept_logs(tmp_path / "none", tmp_path / "empty") == []
    with pytest.raises(lb.Stop) as stop:
        lb.stopped(15, None)
    assert stop.value.code == 124
