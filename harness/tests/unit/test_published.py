"""STANDARD.md §5.1: a run's proofs and verifier files are found by content and published with a
record that matches its manifest; nothing of the prover's is published; a level session enters
results/ only with its record (G2 PUBLISHED), whose dataset path the import leaves as it is.
Every value is a fixture value, not a result."""

import hashlib
import json
import tarfile
from pathlib import Path

import pytest

from iproofs.commands.results import import_run
from iproofs.errors import IProofsError
from iproofs.provenance import file_digest, proof_digest
from iproofs.published import PUBLISHED, plan, problems, record, write_record
from iproofs.schema import SchemaRegistry
from iproofs.serialize import write_json
from iproofs.validate.tree import g2_published

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
RUN_ID = "2026-11-12-fake-l1-w-prover-h200-hosted-1"
REPO = "https://huggingface.co/datasets/example-org/proofs"
REVISION = "0123456789abcdef0123456789abcdef01234567"


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def proof(where: Path, pid: str) -> Path:
    d = where / pid
    d.mkdir(parents=True)
    (d / "body.bin").write_bytes(pid.encode() * 40)
    (d / "tag.bin").write_bytes(b"t" + pid.encode())
    return d


def run(tmp: Path, *, prover: bytes = b"secret key") -> tuple[Path, Path]:
    """A level session's records with three proofs, one verifier file and one prover file;
    the bytes of the proofs and both files under `bytes/`, the records under `run/`."""
    held, run_dir = tmp / "bytes", tmp / "run"
    proofs = [proof(held / "proofs", f"req-{i}") for i in range(3)]
    (held / "commitment").mkdir()
    (held / "commitment" / "key.bin").write_bytes(b"public key")
    (held / "commitment" / "isk.tar").write_bytes(prover)
    run_dir.mkdir()
    parts = [[{"name": f.name, "digest": file_digest(f), "bytes": f.stat().st_size}
              for f in sorted(d.iterdir())] for d in proofs]  # fmt: skip
    write_json(run_dir / "run.json", {"run_id": RUN_ID, "system": "fake", "system_kind": "prover"})
    write_json(run_dir / "manifest.json", {
        "run_id": RUN_ID, "level": {"id": "L1"},
        "proofs": [{"proof_id": d.name, "digest": proof_digest(d), "parts": p, "archive": None}
                   for d, p in zip(proofs, parts, strict=True)],
        "commitment": {"commitment_id": "c" * 64,
                       "verifier_files": [{"name": "key.bin", "digest": sha(b"public key"),
                                           "bytes": 10}],
                       "prover_files": [{"name": "isk.tar", "digest": sha(prover),
                                         "bytes": len(prover)}]},
    })  # fmt: skip
    return run_dir, held


def test_proofs_found_by_content_in_dirs_and_tars_and_the_rest_not_kept(tmp_path: Path) -> None:
    run_dir, held = run(tmp_path)
    archive = tmp_path / "elsewhere" / "anything.tar"  # req-1 as a tar, under another name
    archive.parent.mkdir()
    with tarfile.open(archive, "w") as tar:
        for f in sorted((held / "proofs" / "req-1").iterdir()):
            tar.add(f, arcname=f.name)
    decoy = proof(tmp_path / "decoy", "req-0")  # a proof of the same name, other bytes
    (decoy / "body.bin").write_bytes(b"other")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    p = plan(run_dir, [held / "proofs" / "req-0", archive, decoy.parent, held / "commitment"],
             scratch)  # fmt: skip
    assert list(p.proofs) == ["req-0", "req-1"]
    assert p.not_kept == ["req-2"]
    assert sorted(p.files) == ["proofs/req-0/body.bin", "proofs/req-0/tag.bin",
                               "proofs/req-1/body.bin", "proofs/req-1/tag.bin",
                               "verifier/key.bin"]  # fmt: skip
    for rel, (local, digest) in p.files.items():
        assert file_digest(local) == digest, rel  # the decoy's bytes are never planned
    doc = record(run_dir, p, REPO, REVISION, "runs/job/fake/" + RUN_ID)
    assert REGISTRY.errors("published/1", doc) == []
    assert problems(run_dir, doc) == []
    assert write_record(run_dir, doc, REGISTRY) == run_dir / PUBLISHED
    with pytest.raises(IProofsError, match="published once"):
        write_record(run_dir, doc, REGISTRY)


def test_a_file_with_a_prover_files_digest_stops_the_plan(tmp_path: Path) -> None:
    run_dir, held = run(tmp_path, prover=b"public key")  # the prover's file = a verifier file
    with pytest.raises(IProofsError, match="prover file"):
        plan(run_dir, [held], tmp_path)


def test_a_published_proof_needs_every_verifier_file(tmp_path: Path) -> None:
    run_dir, held = run(tmp_path)
    with pytest.raises(IProofsError, match=r"key\.bin"):
        plan(run_dir, [held / "proofs"], tmp_path)
    lost = plan(run_dir, [held / "commitment"], tmp_path)  # no proof kept: nothing published
    assert (lost.proofs, lost.files, lost.not_kept) == ({}, {}, ["req-0", "req-1", "req-2"])


def test_a_verifier_file_that_is_a_tar_is_published_whole(tmp_path: Path) -> None:
    run_dir, held = run(tmp_path)
    key = held / "commitment" / "key.bin"
    archive = held / "commitment" / "public.tar"  # the verifier file is itself a tar
    with tarfile.open(archive, "w") as tar:
        tar.add(key, arcname="inner.bin")
    key.unlink()
    manifest = json.loads((run_dir / "manifest.json").read_text())
    manifest["commitment"]["verifier_files"] = [
        {"name": "public.tar", "digest": file_digest(archive), "bytes": archive.stat().st_size}
    ]
    write_json(run_dir / "manifest.json", manifest)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    p = plan(run_dir, [held], scratch)
    assert list(p.proofs) == ["req-0", "req-1", "req-2"]
    assert p.files["verifier/public.tar"] == (archive, file_digest(archive))
    assert [f["name"] for f in p.verifier_files] == ["public.tar"]


def test_record_checks_catch_a_wrong_digest_a_missing_proof_and_another_run(
    tmp_path: Path,
) -> None:
    run_dir, held = run(tmp_path)
    doc = record(run_dir, plan(run_dir, [held], tmp_path), REPO, REVISION, "x")
    assert problems(run_dir, doc) == []
    bad = json.loads(json.dumps(doc))
    bad["proofs"][0]["digest"] = sha(b"other")
    bad["not_kept"] = ["req-2"]
    bad["proofs"] = bad["proofs"][:2]
    bad["run_id"] = "2026-11-12-fake-l1-w-prover-h200-hosted-9"
    found = problems(run_dir, bad)
    assert any("req-0" in m for m in found)
    assert any("run_id" in m for m in found)
    bad = json.loads(json.dumps(doc))
    bad["not_kept"] = []  # req-2 is neither published nor listed as lost
    bad["proofs"] = bad["proofs"][:2]
    assert any("not_kept" in m for m in problems(run_dir, bad))


def test_a_level_session_enters_results_only_with_its_record_and_keeps_its_path(
    tmp_path: Path,
) -> None:
    run_dir, held = run(tmp_path)
    root = tmp_path / "repo"
    results = root / "results"
    (results / "v1.0" / "fake" / RUN_ID).mkdir(parents=True)  # session 1, already imported
    target = import_run(run_dir, results, "v1.0")
    rel = str(target.relative_to(root) / "manifest.json")
    [found] = g2_published(root, [rel])
    assert (found.rule, found.path) == ("PUBLISHED", rel)
    assert "no published.json" in found.message
    serving = target.parent / (RUN_ID[:-1] + "7")  # a serving baseline's outputs are not proofs
    serving.mkdir()
    for name in ("manifest.json", "run.json"):
        doc = json.loads((target / name).read_text())
        doc |= {"system_kind": "reference"} if name == "run.json" else {}
        write_json(serving / name, doc)
    assert g2_published(root, [str(serving.relative_to(root) / "manifest.json")]) == []
    path = "runs/job/fake/" + RUN_ID
    write_record(run_dir, record(run_dir, plan(run_dir, [held], tmp_path), REPO, REVISION,
                                 path), REGISTRY)  # fmt: skip
    target = import_run(run_dir, results, "v1.0")
    doc = json.loads((target / PUBLISHED).read_text())
    assert doc["run_id"] == target.name != RUN_ID
    assert doc["path"] == path  # the dataset folder, as published
    assert problems(target, doc) == []  # run id and manifest digest name the imported run
    rels = [str(target.relative_to(root) / n) for n in ("manifest.json", PUBLISHED)]
    assert g2_published(root, rels) == []


def test_a_proof_directory_holding_a_tar_part_is_published_with_it(tmp_path: Path) -> None:
    """A proof's part may be a tar (FlashProve 2's keep.tar): it stays a file of its directory,
    so the directory's listing digest is the recorded proof digest."""
    run_dir, held = run(tmp_path)
    req = held / "proofs" / "req-2"
    with tarfile.open(req / "keep.tar", "w") as tar:
        tar.add(req / "tag.bin", arcname="inner.bin")
    manifest = json.loads((run_dir / "manifest.json").read_text())
    (entry,) = [p for p in manifest["proofs"] if p["proof_id"] == "req-2"]
    entry["digest"] = proof_digest(req)
    write_json(run_dir / "manifest.json", manifest)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    p = plan(run_dir, [held], scratch)
    assert list(p.proofs) == ["req-0", "req-1", "req-2"]
    assert p.not_kept == []
    assert p.files["proofs/req-2/keep.tar"] == (req / "keep.tar", file_digest(req / "keep.tar"))
