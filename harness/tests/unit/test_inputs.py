"""Keyed inputs (iproofs.inputs, STANDARD.md §11.1): a folder of files stored under the sha256 of
its manifest, loaded back file by file with its modes through a bucket that keeps none, refused
when a byte, a name or the manifest differs; the runner gives every adapter call the loaded
folder at /io/inputs."""

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from iproofs import cli
from iproofs.adapter import InProcessRunner, StepResult
from iproofs.errors import ErrorKind, IProofsError
from iproofs.inputs import MANIFEST, link_inputs, load, manifest, pack
from iproofs.runner import JobSpec, Runner
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")


def programs(tmp_path: Path) -> Path:
    folder = tmp_path / "programs"
    (folder / "tree/proved/out").mkdir(parents=True)
    (folder / "klv").write_bytes(b"\x7fELF klv")
    (folder / "klv").chmod(0o4777)  # setuid and others' write are never kept
    (folder / "tree/proved/out/lower").write_text("lower")
    (folder / "tree/proved/out/lower").chmod(0o640)
    return folder


def bucket_copy(src: Path, dst: Path) -> Path:
    """An upload and a download: bytes only, every mode dropped."""
    shutil.copytree(src, dst, copy_function=shutil.copyfile)
    for path in dst.rglob("*"):
        path.chmod(0o777 if path.is_dir() else 0o666)
    return dst


def test_the_manifest_lists_each_file_by_sha256_and_kept_mode(tmp_path: Path) -> None:
    folder = programs(tmp_path)
    klv = hashlib.sha256(b"\x7fELF klv").hexdigest()
    lower = hashlib.sha256(b"lower").hexdigest()
    assert manifest(folder).decode() == (
        f"{klv}  0755  klv\n{lower}  0640  tree/proved/out/lower\n")  # fmt: skip


def test_pack_then_load_through_a_bucket_gives_the_same_files_and_modes(tmp_path: Path) -> None:
    digest = pack(programs(tmp_path), tmp_path / "out")
    (stored,) = (tmp_path / "out").iterdir()
    assert digest == f"sha256:{stored.name}"
    assert stored.name == hashlib.sha256((stored / MANIFEST).read_bytes()).hexdigest()
    copy = bucket_copy(stored, tmp_path / "bucket" / stored.name)
    assert load(copy, tmp_path / "job/lean") == digest
    loaded = tmp_path / "job/lean"
    assert (loaded / "programs/klv").stat().st_mode & 0o7777 == 0o755
    assert (loaded / "programs/tree/proved/out/lower").stat().st_mode & 0o777 == 0o640
    assert (loaded / "programs/tree/proved/out/lower").read_text() == "lower"
    assert {p.stat().st_mode & 0o777 for p in loaded.rglob("*") if p.is_dir()} == {0o755}
    assert manifest(loaded / "programs") == (copy / MANIFEST).read_bytes()


def test_a_changed_byte_or_manifest_or_folder_name_is_refused(tmp_path: Path) -> None:
    pack(programs(tmp_path), tmp_path / "out")
    (stored,) = (tmp_path / "out").iterdir()
    byte = bucket_copy(stored, tmp_path / "a" / stored.name)
    (byte / "programs/klv").write_bytes(b"\x7fELF klw")
    renamed = bucket_copy(stored, tmp_path / "b" / ("0" * 64))
    edited = bucket_copy(stored, tmp_path / "c" / stored.name)
    (edited / MANIFEST).write_text((edited / MANIFEST).read_text().replace("0640", "0644"))
    missing = bucket_copy(stored, tmp_path / "d" / stored.name)
    (missing / "programs/klv").unlink()
    for bad in (byte, renamed, edited, missing):
        with pytest.raises(IProofsError) as e:
            load(bad, bad.parent / "loaded")
        assert e.value.kind == ErrorKind.INTEGRITY, bad
        assert not (bad.parent / "loaded").exists()


def test_a_file_the_manifest_does_not_list_is_not_loaded(tmp_path: Path) -> None:
    pack(programs(tmp_path), tmp_path / "out")
    (stored,) = (tmp_path / "out").iterdir()
    (stored / "programs/extra").write_text("x")
    load(stored, tmp_path / "loaded")
    assert not (tmp_path / "loaded/programs/extra").exists()


def test_a_link_or_an_empty_folder_is_never_packed(tmp_path: Path) -> None:
    folder = programs(tmp_path)
    (folder / "link").symlink_to(folder / "klv")
    with pytest.raises(IProofsError):
        pack(folder, tmp_path / "out")
    (tmp_path / "empty").mkdir()
    with pytest.raises(IProofsError):
        pack(tmp_path / "empty", tmp_path / "out")
    assert not (tmp_path / "out").exists()  # refused before anything is written


def test_link_inputs_keeps_its_own_link_and_never_replaces_the_adapters(tmp_path: Path) -> None:
    inputs, io = tmp_path / "inputs", tmp_path / "io"
    inputs.mkdir()
    io.mkdir()
    link_inputs(io, inputs)
    link_inputs(io, inputs)  # the same link: kept
    assert os.readlink(io / "inputs") == str(inputs.resolve())
    other = tmp_path / "io2"
    (other / "inputs").mkdir(parents=True)
    with pytest.raises(IProofsError) as e:
        link_inputs(other, inputs)
    assert e.value.kind == ErrorKind.ADAPTER


def test_cli_pack_and_load_print_the_digest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = programs(tmp_path)
    assert cli.main(["inputs", "pack", str(folder), str(tmp_path / "out")]) == 0
    digest = capsys.readouterr().out.strip()
    stored = tmp_path / "out" / digest.removeprefix("sha256:")
    assert cli.main(["inputs", "load", str(stored), str(tmp_path / "loaded")]) == 0
    assert capsys.readouterr().out.strip() == digest


class Seen:
    """The fake in process, keeping where /io/inputs points at the start of each call."""

    def __init__(self) -> None:
        env = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
               "IPROOFS_FAKE_DELAY_S": "0.0"}  # fmt: skip
        self.inner = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=env)
        self.links: dict[str, str | None] = {}

    def run(self, image: str, subcommand: str, io_dir: Path, **kw: Any) -> StepResult:
        link = io_dir / "inputs"
        self.links[subcommand] = os.readlink(link) if link.is_symlink() else None
        return self.inner.run(image, subcommand, io_dir, **kw)


def test_every_adapter_call_finds_the_loaded_inputs_at_io_inputs(tmp_path: Path) -> None:
    pack(programs(tmp_path), tmp_path / "out")
    (stored,) = (tmp_path / "out").iterdir()
    load(stored, tmp_path / "inputs/lean")
    seen = Seen()
    runner = Runner(seen, root=ROOT, registry=REGISTRY, image="local/in-process@sha256:" + "0" * 64,
                    inputs=tmp_path / "inputs")  # fmt: skip
    run = runner.run(JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False,
                             str(tmp_path / "results"), "v0.1"))  # fmt: skip
    assert json.loads((run / "run.json").read_text())["status"] == "completed"
    assert set(seen.links) >= {"info", "setup", "commit", "prove", "verify"}
    assert set(seen.links.values()) == {str((tmp_path / "inputs").resolve())}
