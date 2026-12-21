"""In-place setups (iproofs.setups, STANDARD.md §10.5): where upstream forbids moving the prover's
secret state, a setup run leaves it in ROOT/setup/state, never archived; each session of the same
job links /io/state to it, commit makes nothing, and prove checks the recorded prover files where
they lie; W' gets its own ROOT/perturbed/state. A state made for another record is refused."""

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from iproofs.adapter import InProcessRunner, StepResult, answer_dirs, read_out
from iproofs.errors import ErrorKind, IProofsError
from iproofs.runner import JobSpec, Runner
from iproofs.schema import SchemaRegistry
from iproofs.setups import (
    ARCHIVE,
    IN_PLACE_SETUP,
    MADE,
    SETUP_RECORD,
    check_made,
    is_in_place,
    link_state,
    load_setup,
    new_in_place,
    write_made,
)

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
UPSTREAM = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
            "IPROOFS_FAKE_DELAY_S": "0.0"}  # fmt: skip
IMAGE = "local/in-process@sha256:" + "0" * 64


def runner(root: Path, **kw: Any) -> Runner:
    containers = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=UPSTREAM)
    return Runner(containers, root=ROOT, registry=REGISTRY, image=IMAGE, in_place=root, **kw)


def spec(results: Path) -> JobSpec:
    return JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(results), "v0.1")


def test_link_state_takes_an_absent_or_empty_io_state_only(tmp_path: Path) -> None:
    state = new_in_place(tmp_path / "root", IN_PLACE_SETUP)
    for io, before in ((tmp_path / "a", None), (tmp_path / "b", "empty")):
        io.mkdir()
        if before:
            (io / "state").mkdir()
        link_state(io, state)
        assert is_in_place(io)
        assert (io / "state").resolve() == state.resolve()
    busy = tmp_path / "c"
    (busy / "state").mkdir(parents=True)
    (busy / "state/own").write_text("x")
    with pytest.raises(IProofsError) as e:
        link_state(busy, state)
    assert e.value.kind == ErrorKind.CONFIG
    assert not is_in_place(busy)
    with pytest.raises(IProofsError):  # a link there already
        link_state(tmp_path / "a", state)


def test_an_in_place_part_is_made_once_and_used_only_for_its_record(tmp_path: Path) -> None:
    root = tmp_path / "root"
    state = new_in_place(root, IN_PLACE_SETUP)
    with pytest.raises(IProofsError):
        new_in_place(root, IN_PLACE_SETUP)
    with pytest.raises(IProofsError):  # not recorded yet
        check_made(root, IN_PLACE_SETUP, {"setup_id": "s"})
    write_made(root, IN_PLACE_SETUP, {"setup_id": "s", "record_digest": "sha256:1"})
    with pytest.raises(IProofsError):
        write_made(root, IN_PLACE_SETUP, {"setup_id": "s", "record_digest": "sha256:1"})
    assert check_made(root, IN_PLACE_SETUP, {"setup_id": "s", "record_digest": "sha256:1"}) == state
    with pytest.raises(IProofsError) as e:
        check_made(root, IN_PLACE_SETUP, {"setup_id": "s", "record_digest": "sha256:2"})
    assert "record_digest" in e.value.message


def test_an_in_place_setup_keeps_no_archive_and_no_prover_side(tmp_path: Path) -> None:
    root = tmp_path / "root"
    made = runner(root).make_setup(spec(tmp_path / "results"))
    doc = json.loads((made / SETUP_RECORD).read_text())
    assert REGISTRY.errors("setup/1", doc) == []
    assert (doc["status"], doc["in_place"], doc["archive"]) == ("completed", True, None)
    assert not (made / ARCHIVE).exists()
    assert not (made / "commitment/prover").exists()
    assert (root / "setup/state/commitment.txt").read_text().strip() == (
        doc["commitment"]["commitment_id"])  # fmt: skip
    setup = load_setup(made, REGISTRY)
    assert json.loads((root / "setup" / MADE).read_text()) == setup.made()


def test_a_session_links_the_state_and_its_record_names_no_archive(tmp_path: Path) -> None:
    root = tmp_path / "root"
    setup = load_setup(runner(root).make_setup(spec(tmp_path / "setups")), REGISTRY)
    run = runner(root, setup=setup, keep_io=True).run(spec(tmp_path / "results"))
    doc = json.loads((run / "run.json").read_text())
    assert doc["status"] == "completed", doc["failure"]
    assert REGISTRY.errors("run/1", doc) == []
    assert doc["setup"]["archive_digest"] is None
    assert doc["setup"]["record_digest"] == setup.digest
    assert os.readlink(run / "io/state") == str((root / "setup/state").resolve())


def test_an_in_place_setup_is_refused_without_its_root_or_another_record(tmp_path: Path) -> None:
    root = tmp_path / "root"
    setup = load_setup(runner(root).make_setup(spec(tmp_path / "setups")), REGISTRY)
    with pytest.raises(IProofsError) as e:
        setup.restore(tmp_path / "io")
    assert e.value.kind == ErrorKind.CONFIG
    made = root / "setup" / MADE
    made.write_text(json.dumps({**setup.made(), "record_digest": "sha256:" + "0" * 64}))
    (tmp_path / "io").mkdir()
    with pytest.raises(IProofsError):
        setup.restore(tmp_path / "io", root)
    assert not is_in_place(tmp_path / "io")


class ListsProverFile:
    """The fake, with commit listing /io/state/commitment.txt as a prover file (a stand-in for an
    adapter whose prover side lives in its state, as FlashProve 2's does)."""

    def __init__(self) -> None:
        self.inner = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=UPSTREAM)

    def run(self, image: str, subcommand: str, io_dir: Path, **kw: Any) -> StepResult:
        result = self.inner.run(image, subcommand, io_dir, **kw)
        out = io_dir / "out.json"
        if subcommand == "commit" and result.exit_code == 0:
            doc = json.loads(out.read_text())
            kept = io_dir / "state/commitment.txt"
            doc["prover_files"] = ["/io/state/commitment.txt"]
            doc["sizes"]["prover_bytes"] = kept.stat().st_size
            out.write_text(json.dumps(doc))  # the answer the runner reads is result.out
            result = replace(result, out=read_out(answer_dirs(io_dir), REGISTRY, subcommand))
        return result


def test_prove_reads_the_recorded_prover_files_where_they_lie(tmp_path: Path) -> None:
    """In place, prove checks each recorded prover file's sha256 where commit left it and never
    copies it over (upstream counts its own uses there): the session completes on the same file."""
    root = tmp_path / "root"
    containers = ListsProverFile()

    def made(**kw: Any) -> Runner:
        return Runner(containers, root=ROOT, registry=REGISTRY, image=IMAGE, in_place=root, **kw)

    setup = load_setup(made().make_setup(spec(tmp_path / "setups")), REGISTRY)
    kept = root / "setup/state/commitment.txt"
    inode = kept.stat().st_ino
    run = made(setup=setup).run(spec(tmp_path / "results"))
    doc = json.loads((run / "run.json").read_text())
    assert doc["status"] == "completed", doc["failure"]
    manifest = json.loads((run / "manifest.json").read_text())
    assert [f["name"] for f in manifest["commitment"]["prover_files"]] == ["commitment.txt"]
    assert kept.stat().st_ino == inode
    assert not list(run.rglob("prover-ro"))


def test_p1_on_an_in_place_session_proves_only_in_its_own_job(tmp_path: Path) -> None:
    """The in-place state is deleted with its job: a later P1 prove of that session (its kept
    proofs uploaded without io/state) is refused, never proved without the session's state."""
    from iproofs.runner import p1_prove_for_run  # noqa: PLC0415

    root = tmp_path / "root"
    setup = load_setup(runner(root).make_setup(spec(tmp_path / "setups")), REGISTRY)
    run = runner(root, setup=setup, keep_io=True).run(spec(tmp_path / "results"))
    (run / "io/state").unlink()  # hf-job.sh keeps the proofs, never the link
    later = Runner(InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=UPSTREAM),
                   root=ROOT, registry=REGISTRY, image=IMAGE)  # fmt: skip
    with pytest.raises(IProofsError) as e:
        p1_prove_for_run(later, run)
    assert e.value.kind == ErrorKind.CONFIG
    assert not (run / "controls-p1").exists()
