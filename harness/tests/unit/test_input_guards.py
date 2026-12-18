"""Inputs the harness must refuse or read right: inverted generation marks, an empty provider,
GGUF headers, Lean's zero-axiom line, `--repetitions` and the release a run's prover CPUs come
from."""

import struct
from pathlib import Path

import pytest

from iproofs import cli, derive
from iproofs.board import _baseline_ok
from iproofs.derive import MARKS_OUT_OF_ORDER, generation_seconds
from iproofs.errors import IProofsError
from iproofs.gguf import read_header
from iproofs.proof_build import axioms_of
from iproofs.runview import RunView
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")


# ---------------------------------------------------------------- derived figures


def mark(name: str, ns: object) -> dict[str, object]:
    return {"name": name, "mono_ns": ns}


def test_generation_marks_out_of_order_give_no_seconds() -> None:
    marks = [mark("generation.start", 3_000_000_000), mark("generation.end", 1_000_000_000)]
    assert generation_seconds(marks) == (None, MARKS_OUT_OF_ORDER)
    assert generation_seconds([mark("generation.start", True), mark("generation.end", 5)]) == (
        None,
        derive.MISSING_MARK,
    )
    assert generation_seconds([mark("generation.start", 0), mark("generation.end", 2 * 10**9)]) == (
        2.0,
        None,
    )


# ---------------------------------------------------------------- GGUF headers


def _s(text: str) -> bytes:
    raw = text.encode()
    return struct.pack("<Q", len(raw)) + raw


def gguf(kvs: list[tuple[str, int]], tensors: list[tuple[str, tuple[int, ...]]],
         pad: bool = True) -> bytes:  # fmt: skip
    """A GGUF v3 file of UINT32 metadata and F32 tensors at offset 0, with no tensor data."""
    head = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kvs))
    head += b"".join(_s(k) + struct.pack("<II", 4, v) for k, v in kvs)
    for name, dims in tensors:
        head += _s(name) + struct.pack("<I", len(dims)) + struct.pack(f"<{len(dims)}Q", *dims)
        head += struct.pack("<IQ", 0, 0)
    return head + b"\0" * (-len(head) % 32 if pad else 0)


def header_of(data: bytes) -> object:
    return read_header(lambda at, n: data[at : at + n], len(data))


def test_gguf_refuses_a_zero_dimension() -> None:
    with pytest.raises(IProofsError, match="dimensions"):
        header_of(gguf([], [("t", (0, 4))]))


def test_gguf_refuses_a_duplicate_metadata_key() -> None:
    header_of(gguf([("a", 1)], []))
    with pytest.raises(IProofsError, match="twice"):
        header_of(gguf([("a", 1), ("a", 2)], []))


def test_gguf_refuses_data_past_the_end_without_tensors() -> None:
    with pytest.raises(IProofsError, match="past"):
        header_of(gguf([("a", 1)], [], pad=False))


# ---------------------------------------------------------------- proof builds and the CLI


def test_lean_zero_axiom_line_is_an_empty_list() -> None:
    log = "info: 'Foo.bar' does not depend on any axioms\n"
    assert axioms_of(log, "Foo.bar") == []
    assert axioms_of(log, "Foo.baz") is None
    assert axioms_of("'Foo.bar' depends on axioms: [propext,\n Quot.sound]", "Foo.bar") == [
        "propext",
        "Quot.sound",
    ]


@pytest.mark.parametrize("n", ["0", "-1"])
def test_run_refuses_repetitions_below_one(n: str, capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["run", "--system", "s", "--workload", "w", "--profile", "p", "--repetitions", n]
    with pytest.raises(SystemExit) as e:
        cli.main(argv)
    assert e.value.code == 2
    assert "at least 1" in capsys.readouterr().err
    assert cli.at_least_one("3") == 3


def test_prover_cpus_come_from_the_runs_release() -> None:
    assert cli._prover_cpus(ROOT, "fidelity-h200x8-hosted", REGISTRY, "v1.0") == 15


# ---------------------------------------------------------------- the rung's baseline run


def test_a_control_or_other_weights_serving_run_is_no_baseline() -> None:
    path = next((ROOT / "results/v1.0/ref-serve").glob("*-l31-8b-*"))
    published = RunView.read(path)
    serving = str(published.get("manifest", "serving_model", "id"))
    assert _baseline_ok(ROOT, published, serving)
    control = RunView(path, {**published.run, "control": True}, published.manifest, None)
    assert not _baseline_ok(ROOT, control, serving)
    model = dict(published.manifest["serving_model"])  # type: ignore[call-overload]
    other = {**published.manifest, "serving_model": {**model, "digest": "sha256:" + "0" * 64}}
    assert not _baseline_ok(ROOT, RunView(path, published.run, other, None), serving)


def test_a_ladder_served_at_another_dtype_than_the_release_is_no_baseline() -> None:
    """§4.5: GPT-2's release is FP32. The 2026-12-04 ladder set no --dtype and its engine
    resolved bfloat16; the 2026-12-09 ladder served float32. A run that records no resolved
    dtype (the 8B's, made before the adapter stored it) is not refused for it."""
    from iproofs.baseline import served_dtype  # noqa: PLC0415

    runs = {p.name[:10]: RunView.read(p) for p in (ROOT / "preview/ref-serve").glob("*-gpt2-*")}
    assert {d: served_dtype(r.path) for d, r in runs.items()} == {
        "2026-12-04": "bfloat16", "2026-12-09": "float32"}  # fmt: skip
    assert not _baseline_ok(ROOT, runs["2026-12-04"], "gpt2-fp32")
    assert _baseline_ok(ROOT, runs["2026-12-09"], "gpt2-fp32")
    path = next((ROOT / "results/v1.0/ref-serve").glob("*-l31-8b-*"))
    assert served_dtype(path) is None
