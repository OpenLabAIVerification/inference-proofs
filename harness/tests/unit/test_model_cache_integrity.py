"""Model and tokenizer caches (STANDARD.md §5.1): a cached tokenizer is hashed before use, a listed
path never leaves its directory, and a cache entry another process put in place first is
used, not a crash or a stray temporary directory."""

import dataclasses
import hashlib
import shutil
from pathlib import Path

import pytest
import yaml

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import ServingModel, Workload, load
from iproofs.schema import SchemaRegistry
from iproofs.serving import (
    ensure_serving_model,
    fetch_no_weights,
    git_blob_id,
    lfs_pointer_blob,
    listing_digest,
)
from iproofs.workloads import ensure_model, load_workload, tokenizer_file

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
TOY = ROOT / "systems/fake/model"


def hub_workload() -> Workload:
    wl = load_workload("fake-tiny-ci", root=ROOT, registry=REGISTRY)
    source = dataclasses.replace(wl.model.source, hub="huggingface", path=None, repo="org/toy")
    return dataclasses.replace(wl, model=dataclasses.replace(wl.model, source=source))


def toy_hub(repo: str, rev: str, files: list[str], into: Path, token: str | None) -> None:
    for name in files:
        (into / name).write_bytes((TOY / name).read_bytes())


def test_cached_model_tokenizer_is_hashed_before_use(tmp_path: Path) -> None:
    wl = hub_workload()
    model = ensure_model(wl, tmp_path, download=toy_hub)
    tok = model / wl.model.tokenizer_file
    assert tokenizer_file(ROOT, wl, tmp_path, download=toy_hub) == tok
    model.chmod(0o755)
    tok.chmod(0o644)
    tok.write_text("{}")  # a changed tokenizer would change every prompt
    with pytest.raises(IProofsError) as e:
        tokenizer_file(ROOT, wl, tmp_path, download=toy_hub)
    assert e.value.kind is ErrorKind.INTEGRITY
    tok.unlink()
    good = tmp_path / "elsewhere.json"
    good.write_bytes((TOY / wl.model.tokenizer_file).read_bytes())
    tok.symlink_to(good)  # right bytes, but not the cache's own file
    with pytest.raises(IProofsError) as e:
        tokenizer_file(ROOT, wl, tmp_path, download=toy_hub)
    assert e.value.kind is ErrorKind.INTEGRITY


@pytest.mark.parametrize("name", ["../escape.json", "/etc/escape.json"])
def test_tokenizer_path_outside_the_cache_refused(tmp_path: Path, name: str) -> None:
    wl = hub_workload()
    wl = dataclasses.replace(wl, model=dataclasses.replace(wl.model, tokenizer_file=name))
    with pytest.raises(IProofsError) as e:
        tokenizer_file(ROOT, wl, tmp_path, download=toy_hub)
    assert e.value.kind is ErrorKind.CONFIG


def test_model_another_process_placed_first_is_used(tmp_path: Path) -> None:
    wl = hub_workload()
    target = tmp_path / "models" / wl.model.digest.removeprefix("sha256:")

    def racing(repo: str, rev: str, files: list[str], into: Path, token: str | None) -> None:
        toy_hub(repo, rev, files, into, token)
        target.mkdir(parents=True)  # the other process renames its copy in meanwhile
        toy_hub(repo, rev, files, target, token)

    assert ensure_model(wl, tmp_path, download=racing) == target
    assert [p.name for p in (tmp_path / "models").iterdir()] == [target.name]  # no .tmp-*


def tiny(tmp_path: Path) -> tuple[ServingModel, dict[str, bytes]]:
    data = {"config.json": b'{"torch_dtype": "bfloat16"}\n', "w.safetensors": b"\x00" * 16}
    files = []
    for path, body in data.items():
        sha = hashlib.sha256(body).hexdigest()
        lfs = path.endswith(".safetensors")
        files.append({"path": path, "sha256": sha, "bytes": len(body),
                      "storage": "lfs" if lfs else "git",
                      "publisher_blob": lfs_pointer_blob(sha, len(body)) if lfs
                      else git_blob_id(body)})  # fmt: skip
    doc = yaml.safe_load((ROOT / "workloads/serving/llama-3.1-8b-instruct-bf16.yaml").read_text())
    doc["model"]["files"] = files
    doc["model"]["digest"] = listing_digest((str(f["path"]), str(f["sha256"])) for f in files)
    out = tmp_path / "tiny.yaml"
    out.write_text(yaml.safe_dump(doc))
    rec = load(out, REGISTRY)
    assert isinstance(rec, ServingModel)
    return rec, data


def test_serving_model_another_process_placed_first_is_used(tmp_path: Path) -> None:
    rec, data = tiny(tmp_path)
    target = tmp_path / "cache" / "models" / rec.model.digest.removeprefix("sha256:")

    def racing(repo: str, rev: str, files: list[str], into: Path, token: str | None) -> None:
        target.mkdir(parents=True)
        for f in files:
            (into / f).write_bytes(data[f])
            (target / f).write_bytes(data[f])

    assert ensure_serving_model(rec, tmp_path / "cache", download=racing) == target
    assert [p.name for p in target.parent.iterdir()] == [target.name]


def test_serving_model_all_from_publisher_asks_the_mirror_nothing(tmp_path: Path) -> None:
    rec, data = tiny(tmp_path)
    files = tuple(dataclasses.replace(f, source="publisher") for f in rec.model.files)
    rec = dataclasses.replace(rec, model=dataclasses.replace(rec.model, files=files))
    calls: list[str] = []

    def download(repo: str, rev: str, names: list[str], into: Path, token: str | None) -> None:
        calls.append(repo)
        for f in names:
            (into / f).write_bytes(data[f])

    ensure_serving_model(rec, tmp_path / "cache", download=download, token="t")
    assert calls == [rec.publisher.release.repo]


def test_serving_file_path_outside_the_directory_refused(tmp_path: Path) -> None:
    rec, data = tiny(tmp_path)
    bad = dataclasses.replace(rec.model.files[0], path="../config.json")
    rec = dataclasses.replace(rec, model=dataclasses.replace(
        rec.model, files=(bad, rec.model.files[1])))  # fmt: skip
    out = tmp_path / "fetched"

    def download(repo: str, rev: str, names: list[str], into: Path, token: str | None) -> None:
        for f in names:
            (into / f).write_bytes(data[Path(f).name])

    with pytest.raises(IProofsError) as e:
        fetch_no_weights(rec, out, download=download)
    assert e.value.kind is ErrorKind.CONFIG
    shutil.rmtree(out)
