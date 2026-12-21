"""verifier_setup for FlashProve 2 (STANDARD.md §6.4): the key's texts from the provider's kit
go to `./fp index TEXTS... KEYS --from PUBLIC` (U/guide/client.md L44), which makes and keeps the
unlisted key here; the key it makes must be the one COMMITMENTS pins, and verify checks with it."""

import io
import json
import lzma
import shutil
import tarfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from flashprove_fixtures import command_lines, commands, load, proved_prompts, run_step

TEXTS = {"model": b"model M\n", "constraints": b"constraints C\n", "par": b"protocol P\n"}


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def packed(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as tar:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    return buffer.getvalue()


def session(adapter: ModuleType) -> dict[str, Any]:
    c = run_step(adapter, "commit", model_dir="/models")
    prompts = proved_prompts(1)
    adapter.host("/io/proved-prompts.jsonl").write_text(json.dumps(prompts[0]) + "\n")
    p = run_step(adapter, "prove", per_batch=1, commitment_id=c["commitment_id"],
                 model_dir="/models", prover_files=c["prover_files"],
                 prompts_file="/io/proved-prompts.jsonl", batch_size=1, batches=1)  # fmt: skip
    return {"commit": c, "prove": p}


def verifier_setup(adapter: ModuleType, c: dict[str, Any]) -> dict[str, Any]:
    adapter.host("/io/verifier-home").mkdir(exist_ok=True)
    fields = {"commitment_id": c["commitment_id"], "verifier_files": c["verifier_files"],
              "verifier_home": "/io/verifier-home"}  # fmt: skip
    return run_step(adapter, "verifier_setup", **fields)


# ------------------------------------------------------------------ the key's texts, by hand


def test_the_texts_come_from_a_packed_kit(adapter: ModuleType, tmp_path: Path) -> None:
    public = tmp_path / "public"
    public.mkdir()
    (public / "kit.txz").write_bytes(packed({**TEXTS, "prove": b"prove\n", "ranges.thin": b"r"}))
    assert adapter.key_texts(public, tmp_path / "kit") == ["model", "prove", "constraints", "par"]
    assert {p.name: p.read_bytes() for p in (tmp_path / "kit").iterdir()} == {
        **TEXTS, "prove": b"prove\n"}  # fmt: skip


def test_the_texts_come_from_a_kit_folder_packed_file_by_file(
    adapter: ModuleType, tmp_path: Path
) -> None:
    folder = tmp_path / "public/kit"
    folder.mkdir(parents=True)
    (folder / "model.xz").write_bytes(lzma.compress(TEXTS["model"]))
    (folder / "constraints").write_bytes(TEXTS["constraints"])
    (folder / "par.xz").write_bytes(lzma.compress(TEXTS["par"]))
    assert adapter.key_texts(tmp_path / "public", tmp_path / "kit") == [
        "model", "constraints", "par"]  # fmt: skip
    assert {p.name: p.read_bytes() for p in (tmp_path / "kit").iterdir()} == TEXTS


def test_a_kit_without_par_is_refused(adapter: ModuleType, tmp_path: Path) -> None:
    public = tmp_path / "public"
    public.mkdir()
    (public / "kit.txz").write_bytes(packed({"model": b"m", "constraints": b"c"}))
    with pytest.raises(SystemExit, match="no par"):
        adapter.key_texts(public, tmp_path / "kit")


# ------------------------------------------------------------------ through the stub


def test_fp_index_gets_the_texts_lean_and_the_verifier_homes_cache(adapter: ModuleType) -> None:
    done = session(adapter)
    before = len(commands(adapter))
    out = verifier_setup(adapter, done["commit"])
    v = "/io/verifier-home"
    assert commands(adapter)[before:] == [
        ["/opt/venv/bin/python3", "/src/fp", "index", f"{v}/kit/model", f"{v}/kit/constraints",
         f"{v}/kit/par", f"{v}/keys", "--from", f"{v}/public"],
    ]  # fmt: skip
    env = command_lines(adapter)[-1]["env"]
    assert (env["KL"], env["XDG_CACHE_HOME"], env["HOME"]) == (
        "/io/inputs/lean/programs", f"{v}/home/.cache", f"{v}/home")  # fmt: skip
    assert (out["ready"], out["warnings"]) == (True, [])
    assert (adapter.host(v) / "keys/verifier").is_file()


def test_a_key_other_than_commitments_vk_is_refused(adapter: ModuleType) -> None:
    """The made key must be the provider's: COMMITMENTS pins another vk, so nothing checks."""
    done = session(adapter)
    store = adapter.host("/io/store")
    store.mkdir()
    files = []
    for f in done["commit"]["verifier_files"]:
        shutil.copyfile(adapter.host(f), store / Path(f).name)
        files.append(f"/io/store/{Path(f).name}")
    pins = json.loads((store / "commitments.json").read_text())
    (store / "commitments.json").write_text(json.dumps({**pins, "vk": "0" * 64}))
    with pytest.raises(SystemExit, match="COMMITMENTS pins"):
        verifier_setup(adapter, {**done["commit"], "verifier_files": files})


def test_verify_without_the_made_key_is_refused(adapter: ModuleType) -> None:
    done = session(adapter)
    verifier_setup(adapter, done["commit"])
    adapter.host("/io/verifier-home/keys/verifier").unlink()
    c = done["commit"]
    with pytest.raises(SystemExit, match="the key verifier_setup made"):
        run_step(adapter, "verify", commitment_id=c["commitment_id"],
                 verifier_files=c["verifier_files"], request=proved_prompts(1)[0],
                 claimed_output=done["prove"]["proofs"][0]["claimed_output"],
                 proof_dir="/io/proofs/req-0", verifier_home="/io/verifier-home")  # fmt: skip
