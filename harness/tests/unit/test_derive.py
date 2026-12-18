import json
import math
from pathlib import Path

import pytest

from iproofs.derive import (
    COMPUTE,
    FORMULAS,
    QuantityTree,
    derive_repetition,
    measured,
    recompute,
    scope_seconds,
)
from iproofs.errors import ErrorKind, IProofsError
from iproofs.quantity import NullReason, Scope, Unit
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "harness/tests/fixtures/derive/worked-example"
RUN = "results/v0.1/fake/2026-11-20-fake-fake-tiny-ci-ci-cpu-1/run.json"
PARAMS_REF = f"{RUN}#/inputs/active_parameters_per_token"  # §4.2 #20: copied into run.json
BITS_REF = f"{RUN}#/inputs/weight_bits"
NS = 1_000_000_000
UNITS = {
    "tokens_covered_total": Unit.TOKEN,
    "requests_count": Unit.COUNT, "proof_bytes_total": Unit.B, "verify_seconds_total": Unit.S,
    "proofs_count": Unit.COUNT,
}  # fmt: skip


def q(name: str, value: float | None, reason: str | None = None) -> QuantityTree:
    scope = Scope.VERIFY if UNITS.get(name) is Unit.S else None
    return measured(value, UNITS.get(name, Unit.S), scope, f"{RUN}#/raw",
                    None if reason is None else NullReason(reason))  # fmt: skip


def asserted(value: float, unit: Unit, ref: str) -> QuantityTree:
    return {"value": value, "unit": str(unit), "scope": None, "grade": "asserted",
            "source": {"kind": "reference_file", "ref": ref},
            "null_reason": None}  # fmt: skip


def worked_example() -> tuple[dict[str, QuantityTree], dict[str, QuantityTree]]:
    inputs = json.loads((FIXTURE / "inputs.json").read_text())
    events = {k: round(v * NS) for k, v in inputs["events_s"].items()}
    releases = [round(r * NS) for r in inputs["releases_s"]]
    metrics: dict[str, QuantityTree] = {k: q(k, v) for k, v in inputs["metrics"].items()}
    metrics |= scope_seconds(events, releases, run_json=RUN)
    out = derive(metrics, gpus=inputs["gpus"], params=inputs["active_parameters_per_token"],
                 bits=inputs["weight_bits"])  # fmt: skip
    return metrics, out


def derive(
    metrics: dict[str, QuantityTree],
    *,
    gpus: int = 1,
    params: float = 8e9,
    bits: float | None = 8.0,
    reference: bool = False,
) -> dict[str, QuantityTree]:
    return derive_repetition(
        metrics,
        run_json=RUN,
        harness_version="0.1.0",
        gpus=gpus,
        active_parameters=(PARAMS_REF, asserted(params, Unit.COUNT, PARAMS_REF)),
        weight_bits=(
            BITS_REF,
            None if bits is None else asserted(bits, Unit.BIT_PER_WEIGHT, BITS_REF),
        ),
        first_proof_tokens=(f"{RUN}#/proofs/0/tokens_covered", q("tokens_covered_total", 1000)),
        reference=reference,
        gpu_count=(GPUS_REF, asserted(gpus, Unit.COUNT, GPUS_REF)),
    )


GPUS_REF = f"{RUN}#/inputs/gpu_count"


def test_gpu_seconds_per_token_x4() -> None:
    """D-GSPT = D-SPT x gpus, 0.0125 x 1 on the worked example and 0.0125 x 4 on a 4-GPU
    profile (fixture values)."""
    metrics, out = worked_example()
    assert out["gpu_seconds_per_token_prove.session"]["value"] == 0.0125
    x4 = derive(dict(metrics), gpus=4)
    gspt = x4["gpu_seconds_per_token_prove.session"]
    assert gspt["value"] == pytest.approx(0.05, rel=1e-12)
    assert (gspt["unit"], gspt["scope"], gspt["grade"]) == (
        "gpu_s/token",
        "prove.session",
        "derived",
    )
    assert gspt["source"]["inputs"] == [f"{RUN}#/metrics/seconds_per_token_prove.session", GPUS_REF]  # type: ignore[index]
    spt = x4["seconds_per_token_prove.session"]
    inputs = [(f"{RUN}#/metrics/seconds_per_token_prove.session", spt),
              (GPUS_REF, asserted(4, Unit.COUNT, GPUS_REF))]  # fmt: skip
    assert recompute(gspt, inputs, 0) == gspt  # G4 recomputes it from its stored inputs


def test_gspt_without_gpu_count_is_absent() -> None:
    """A CPU-only test profile records no GPU count: no D-GSPT-S. A run prices nothing."""
    metrics, _ = worked_example()
    out = derive_repetition(
        metrics, run_json=RUN, harness_version="0.1.0", gpus=2,
        active_parameters=(PARAMS_REF, asserted(8e9, Unit.COUNT, PARAMS_REF)),
        weight_bits=(BITS_REF, asserted(8.0, Unit.BIT_PER_WEIGHT, BITS_REF)),
        first_proof_tokens=("t", None),
    )  # fmt: skip
    assert not [k for k in out if k.startswith(("gpu_seconds", "cost_"))]


def test_a_stored_cost_recomputes_with_the_profiles_gpus() -> None:
    """A run stored before 2026-11-09 names two inputs of D-COST-1K-S (no GPU count): G4 takes
    the profile's 2 GPUs, 0.0125 x 1,000 x 2 x 3.6 / 3,600 = 0.025 USD."""
    spt = derive(worked_example()[0])["seconds_per_token_prove.session"]
    price = asserted(3.6, Unit.USD_PER_GPU_HOUR, "p")
    stored = {"value": 0.025, "unit": "USD/1k_token", "scope": "prove.session",
              "grade": "derived", "null_reason": None,
              "source": {"kind": "derivation", "ref": "derive:D-COST-1K-S@0.1.0",
                         "inputs": ["s", "p"]}}  # fmt: skip
    again = recompute(stored, [("s", spt), ("p", price)], 2)
    assert again["value"] == pytest.approx(0.025, rel=1e-12)


def test_worked_example() -> None:
    """Every hand-computed value (test fixture, not a result)."""
    metrics, out = worked_example()
    expected = json.loads((FIXTURE / "expected.json").read_text())
    for name, want in expected.items():
        got = (metrics | out)[name]["value"]
        assert isinstance(got, float | int), name
        assert math.isclose(got, want, rel_tol=1e-12), (name, got, want)


def test_derived_labels() -> None:
    _, out = worked_example()
    rate = out["rate_prove.session"]
    assert (rate["unit"], rate["scope"], rate["grade"]) == ("token/s", "prove.session", "derived")
    assert rate["source"] == {
        "kind": "derivation",
        "ref": "derive:D-RATE-S@0.1.0",
        "inputs": [f"{RUN}#/metrics/tokens_covered_total", f"{RUN}#/metrics/prove_session_seconds"],
    }


def test_outputs_are_schema_valid() -> None:
    registry = SchemaRegistry.from_tree(ROOT / "schema")
    _, out = worked_example()
    for name, value in out.items():
        assert registry.errors("quantity/1", value, def_name="quantity") == [], name


def test_null_div() -> None:
    """TC-NULL-DIV: zero tokens or zero seconds give null, never NaN, infinity or 0."""
    metrics, _ = worked_example()
    metrics["tokens_covered_total"] = q("tokens_covered_total", 0)
    out = derive(metrics)
    for name in ("rate_prove.session", "proof_bytes_per_token", "verify_seconds_per_token",
                 "commit_seconds_per_token_h1", "tokens_covered_per_proof"):  # fmt: skip
        assert out[name]["value"] is None, name
        assert out[name]["null_reason"] == "not_applicable", name


def test_a_reused_setup_nulls_the_commit_formulas() -> None:
    """A session that reused a setup records commit seconds null `setup_reused`; D-COMMIT-AMORT
    carries that reason, the session scope keeps its value."""
    metrics, _ = worked_example()
    metrics["commit_seconds"] = measured(None, Unit.S, Scope.COMMIT, f"{RUN}#/setup",
                                         NullReason.SETUP_REUSED)  # fmt: skip
    out = derive(metrics)
    for name in ("commit_seconds_per_token_h1", "commit_seconds_per_token_h1000"):
        assert (out[name]["value"], out[name]["null_reason"]) == (None, "setup_reused"), name
    assert out["rate_prove.session"]["value"] is not None


@pytest.mark.parametrize(("params", "bits"), [(0.0, 8.0), (8e9, 0.0)])
def test_null_div_active_weight_bits(params: float, bits: float) -> None:
    """TC-NULL-DIV for D-SPAB-S: zero parameters or zero weight bits (reachable through a G4
    recompute of an edited input) give null `not_applicable`, never infinity."""
    metrics, _ = worked_example()
    q = derive(metrics, params=params, bits=bits)[SPAB]
    assert (q["value"], q["null_reason"]) == (None, "not_applicable")


def test_null_input_reason_propagates() -> None:
    metrics, _ = worked_example()
    metrics["prove_session_seconds"] = measured(None, Unit.S, Scope.PROVE_SESSION, f"{RUN}#/x",
                                                NullReason.SETUP_REUSED)  # fmt: skip
    out = derive(metrics)
    assert out["rate_prove.session"]["value"] is None
    assert out["rate_prove.session"]["null_reason"] == "setup_reused"


def test_missing_input_is_missing_input() -> None:
    out = derive({})
    assert out["verify_seconds_per_token"]["null_reason"] == "missing_input"


def test_adapter_input_refused() -> None:
    """INV-GRADE-2: adapter-reported timings never feed a formula."""
    metrics, _ = worked_example()
    adapter = dict(metrics["verify_seconds_total"])
    adapter["source"] = {"kind": "adapter", "ref": f"{RUN}#/adapter_phases/verify"}
    metrics["verify_seconds_total"] = adapter
    with pytest.raises(IProofsError) as e:
        derive(metrics)
    assert e.value.kind is ErrorKind.INTERNAL


def test_quality_flags_are_or_of_inputs() -> None:
    """INV-QTY-9: a degraded input marks the derived value degraded."""
    metrics, _ = worked_example()
    metrics["proof_bytes_total"] = {**metrics["proof_bytes_total"], "quality": {"degraded": True}}
    out = derive(metrics)
    assert out["proof_bytes_per_token"]["quality"] == {"degraded": True}
    assert "quality" not in out["verify_seconds_per_token"]


def test_tokens_covered_per_proof_worked_example() -> None:
    """TC-TPP-WORKED: worked example D-TPP row, 5,000 / 5 = 1,000 token (fixture)."""
    _, out = worked_example()
    tpp = out["tokens_covered_per_proof"]
    assert isinstance(tpp["value"], float)
    assert math.isclose(tpp["value"], 1000.0, rel_tol=1e-12)
    assert (tpp["grade"], tpp["unit"], tpp["scope"], tpp["null_reason"]) == (
        "derived", "token", None, None
    )  # fmt: skip


def test_tokens_covered_per_proof_zero_is_null() -> None:
    """TC-TPP-ZERO: zero proofs, or zero tokens over 5 proofs, give null `not_applicable`."""
    metrics, _ = worked_example()
    for edit in ({"proofs_count": q("proofs_count", 0)},
                 {"tokens_covered_total": q("tokens_covered_total", 0)}):  # fmt: skip
        tpp = derive(metrics | edit)["tokens_covered_per_proof"]
        assert tpp["value"] is None, edit
        assert tpp["null_reason"] == "not_applicable", edit


def test_tokens_covered_per_proof_reference_is_null() -> None:
    """TC-TPP-REFERENCE: a `kind: reference` repetition (1 proof, 4,608 token; fixture values,
    not a result) gives null `not_applicable` (INV-DERIVE-6)."""
    metrics = {"proofs_count": q("proofs_count", 1),
               "tokens_covered_total": q("tokens_covered_total", 4608)}  # fmt: skip
    assert derive(metrics)["tokens_covered_per_proof"]["value"] == 4608.0  # control: a prover
    tpp = derive(metrics, reference=True)["tokens_covered_per_proof"]
    assert tpp["value"] is None
    assert tpp["null_reason"] == "not_applicable"


def test_tokens_covered_per_proof_source() -> None:
    """TC-TPP-SOURCE: formula id and inputs in order, tokens then proofs (INV-DERIVE-4)."""
    _, out = worked_example()
    assert out["tokens_covered_per_proof"]["source"] == {
        "kind": "derivation",
        "ref": "derive:D-TPP@0.1.0",
        "inputs": [f"{RUN}#/metrics/tokens_covered_total", f"{RUN}#/metrics/proofs_count"],
    }


def test_formula_registry_names_every_emitted_id() -> None:
    """INV-QTY-6: every formula id derive emits is in FORMULAS, so a page can name it."""
    _, out = worked_example()
    emitted = {str(v["source"]["ref"]).split(":")[1].split("@")[0] for v in out.values()}  # type: ignore[index]
    assert emitted | {"D-STAT"} <= set(FORMULAS)
    assert set(COMPUTE) <= set(FORMULAS)


SPAB = "seconds_per_active_weight_bit_token_prove.session"


def test_seconds_per_active_weight_bit_worked_example() -> None:
    """TC-SPAB-WORKED: worked example D-SPAB row, 0.0125 / (8.0e9 x 8) = 1.953125e-13
    s/bit_token (fixture values, not a result), with its labels."""
    _, out = worked_example()
    spab = out[SPAB]
    assert isinstance(spab["value"], float)
    assert math.isclose(spab["value"], 1.953125e-13, rel_tol=1e-12)
    assert (spab["grade"], spab["unit"], spab["scope"], spab["null_reason"]) == (
        "derived", "s/bit_token", "prove.session", None
    )  # fmt: skip


def test_seconds_per_active_weight_bit_source() -> None:
    """TC-SPAB-SOURCE: formula id and inputs in order: D-SPT-S, parameters, weight bits."""
    _, out = worked_example()
    assert out[SPAB]["source"] == {
        "kind": "derivation",
        "ref": "derive:D-SPAB-S@0.1.0",
        "inputs": [
            f"{RUN}#/metrics/seconds_per_token_prove.session",
            PARAMS_REF,
            BITS_REF,
        ],
    }


def test_seconds_per_active_weight_bit_no_bits_is_missing_input() -> None:
    """TC-SPAB-NO-BITS: a workload record without weight bits gives null `missing_input`."""
    metrics, _ = worked_example()
    out = derive(metrics, bits=None)
    assert (out[SPAB]["value"], out[SPAB]["null_reason"]) == (None, "missing_input")
    assert out["seconds_per_token_prove.session"]["value"] is not None  # the time is still there


def test_seconds_per_active_weight_bit_recorded_null_bits() -> None:
    """TC-SPAB-NO-BITS as the runner records it: run.json `inputs.weight_bits` is a null
    asserted quantity with `missing_input` (§4.2 #20), which D-SPAB-S passes on."""
    metrics, _ = worked_example()
    null_bits = {**asserted(8.0, Unit.BIT_PER_WEIGHT, BITS_REF), "value": None,
                 "null_reason": "missing_input"}  # fmt: skip
    out = derive_repetition(
        metrics, run_json=RUN, harness_version="0.1.0", gpus=1,
        active_parameters=(PARAMS_REF, asserted(8e9, Unit.COUNT, PARAMS_REF)),
        weight_bits=(BITS_REF, null_bits), first_proof_tokens=("t", None),
    )  # fmt: skip
    assert (out[SPAB]["value"], out[SPAB]["null_reason"]) == (None, "missing_input")


def test_seconds_per_active_weight_bit_reference_is_null() -> None:
    """TC-SPAB-REFERENCE: a `kind: reference` row gives null `not_applicable` (INV-DERIVE-7)."""
    metrics, _ = worked_example()
    q = derive(metrics, reference=True)[SPAB]
    assert (q["value"], q["null_reason"]) == (None, "not_applicable")


BPAB = "proof_bytes_per_active_weight_bit_token"
VSPAB = "verify_seconds_per_active_weight_bit_token"


def per_bit_case(
    proofs: int,
    tokens_per_proof: int,
    bytes_per_proof: float,
    verify_per_proof: float,
    params: float,
    bits: float,
) -> dict[str, QuantityTree]:
    """One repetition's recorded totals (fixture values, not a result), derived."""
    metrics = {
        "proofs_count": q("proofs_count", proofs),
        "tokens_covered_total": q("tokens_covered_total", proofs * tokens_per_proof),
        "proof_bytes_total": q("proof_bytes_total", proofs * bytes_per_proof),
        "verify_seconds_total": q("verify_seconds_total", proofs * verify_per_proof),
    }
    return derive(metrics, params=params, bits=bits)


def test_per_bit_proof_size_and_check_time_flashprove_like() -> None:
    """TC-BPAB-WORKED, TC-VSPAB-WORKED, a FlashProve-like case (fixture values, not a result):
    120 proofs of 1,024 positions each, 17,408,000 B and 17.408 s to check per proof, 17e9
    active parameters at 4 bits, so 6.8e10 bits of active weights per token.
    D-BPT = 120 x 17,408,000 / (120 x 1,024) = 17,000 B/token;
    D-BPAB = 17,000 / 6.8e10 = 2.5e-7 B/bit_token (250 B per token per Gbit).
    D-VSPT = 120 x 17.408 / (120 x 1,024) = 0.017 s/token;
    D-VSPAB = 0.017 / 6.8e10 = 2.5e-13 s/bit_token (0.25 ms per token per Gbit)."""
    out = per_bit_case(120, 1024, 17_408_000, 17.408, 17e9, 4.0)
    assert math.isclose(out["proof_bytes_per_token"]["value"], 17_000, rel_tol=1e-12)  # type: ignore[arg-type]
    assert math.isclose(out[BPAB]["value"], 2.5e-7, rel_tol=1e-12)  # type: ignore[arg-type]
    assert math.isclose(out[VSPAB]["value"], 2.5e-13, rel_tol=1e-12)  # type: ignore[arg-type]
    assert (out[BPAB]["unit"], out[BPAB]["scope"], out[BPAB]["grade"]) == (
        "B/bit_token", None, "derived")  # fmt: skip
    assert (out[VSPAB]["unit"], out[VSPAB]["scope"], out[VSPAB]["grade"]) == (
        "s/bit_token", "verify", "derived")  # fmt: skip
    assert out[BPAB]["source"] == {
        "kind": "derivation",
        "ref": "derive:D-BPAB@0.1.0",
        "inputs": [f"{RUN}#/metrics/proof_bytes_per_token", PARAMS_REF, BITS_REF],
    }
    assert out[VSPAB]["source"]["inputs"] == [  # type: ignore[index]
        f"{RUN}#/metrics/verify_seconds_per_token", PARAMS_REF, BITS_REF]  # fmt: skip


def test_per_bit_proof_size_and_check_time_sash_like() -> None:
    """TC-BPAB-WORKED, TC-VSPAB-WORKED, a SASH-like case (fixture values, not a result): one
    proof of 1,088 positions (1,024 prompt and 64 output), 43,520,000,000 B and 3,481.6 s to
    check, 8e9 active parameters at 8 bits, so 6.4e10 bits of active weights per token.
    D-BPT = 43,520,000,000 / 1,088 = 40,000,000 B/token;
    D-BPAB = 40,000,000 / 6.4e10 = 6.25e-4 B/bit_token (625 kB per token per Gbit).
    D-VSPT = 3,481.6 / 1,088 = 3.2 s/token;
    D-VSPAB = 3.2 / 6.4e10 = 5e-11 s/bit_token (50 ms per token per Gbit)."""
    out = per_bit_case(1, 1088, 43_520_000_000, 3481.6, 8e9, 8.0)
    assert math.isclose(out["verify_seconds_per_token"]["value"], 3.2, rel_tol=1e-12)  # type: ignore[arg-type]
    assert math.isclose(out[BPAB]["value"], 6.25e-4, rel_tol=1e-12)  # type: ignore[arg-type]
    assert math.isclose(out[VSPAB]["value"], 5e-11, rel_tol=1e-12)  # type: ignore[arg-type]


def test_per_bit_proof_size_and_check_time_nulls() -> None:
    """No weight bits: both null `missing_input`; a reference row: both null `not_applicable`."""
    metrics = {"proofs_count": q("proofs_count", 1),
               "tokens_covered_total": q("tokens_covered_total", 1000),
               "proof_bytes_total": q("proof_bytes_total", 1e6),
               "verify_seconds_total": q("verify_seconds_total", 1.0)}  # fmt: skip
    for kw, reason in (({"bits": None}, "missing_input"), ({"reference": True}, "not_applicable")):
        out = derive(metrics, **kw)
        for name in (BPAB, VSPAB):
            assert (out[name]["value"], out[name]["null_reason"]) == (None, reason), (name, kw)
