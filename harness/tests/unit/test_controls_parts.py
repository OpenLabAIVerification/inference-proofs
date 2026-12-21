"""Split suites (STANDARD.md §10.5), the pure part: seeds, subsets, part names and the merge
checks."""

from typing import Any

import pytest

from iproofs import controls as ctl
from iproofs.errors import IProofsError

SUITE = ["C1", "C2", "C3", "P1"]
SEED = "0x0123456789abcdef"
HOST = {"machine": {"provider": "undeclared"}, "nonconforming": []}
HARNESS = {"version": "0.1.0", "commit": "a" * 40, "dirty": False}
IMAGE = "local/in-process@sha256:" + "0" * 64


def record(cid: str, outcome: str = "rejected") -> dict[str, object]:
    side = "prover" if cid == "P1" else "verifier"
    return {"id": cid, "side": side, "source": "shared", "expected": ["rejected"],
            "twin": {"verdict": "accept", "raw_exit_code": 0}, "trials": [],
            "outcome": outcome, "passed": outcome == "rejected", "note": None}  # fmt: skip


def part(*ids: str, **changes: object) -> dict[str, Any]:
    same: dict[str, object] = {
        "run_id": "2026-11-09-fake-fake-tiny-ci-ci-cpu-1",
        "run_manifest_digest": "sha256:" + "0" * 64,
        "control_seed": SEED,
        "seed_record_digest": "sha256:" + "1" * 64,
        "perturbed_commitment": None,
    }
    recorded = {"host": HOST, "harness": HARNESS, "image": IMAGE}
    doc = ctl.part_document(same, recorded, ids, [record(cid) for cid in ids])
    return doc | changes


@pytest.mark.parametrize(
    ("text", "seed"),
    [
        ("0x0123456789abcdef", "0x0123456789abcdef"),
        ("0X0123456789ABCDEF", "0x0123456789abcdef"),
        ("0x1", "0x0000000000000001"),
        ("1", "0x0000000000000001"),
        ("0", "0x0000000000000000"),
        ("18446744073709551615", "0xffffffffffffffff"),
    ],
)
def test_seed_hex_or_decimal_in_recorded_form(text: str, seed: str) -> None:
    assert ctl.parse_control_seed(text) == seed
    assert ctl.CONTROL_SEED_RE.fullmatch(seed)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("18446744073709551616", "above 2\\*\\*64"),
        ("0x", "64-bit value"),
        ("0x10000000000000000", "64-bit value"),
        ("-1", "64-bit value"),
        ("seed", "64-bit value"),
        (" 1", "64-bit value"),
    ],
)
def test_seed_refused(text: str, message: str) -> None:
    with pytest.raises(IProofsError, match=message):
        ctl.parse_control_seed(text)


def test_only_in_suite_order_across_repeats() -> None:
    assert ctl.parse_only(["P1,C1", "C2"], SUITE) == ("C1", "C2", "P1")
    assert ctl.parse_only([" P1 "], SUITE) == ("P1",)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ([], "unknown control ''"),
        ([""], "unknown control ''"),
        (["C1,C9"], "unknown control 'C9'; this suite is C1, C2, C3, P1"),
        (["C1", "C1,C2"], "names C1 twice"),
    ],
)
def test_only_refused(values: list[str], message: str) -> None:
    with pytest.raises(IProofsError, match=message):
        ctl.parse_only(values, SUITE)


def test_part_name_carries_seed_and_subset() -> None:
    name = ctl.part_name(SEED, ("C1", "C2"))
    assert name.startswith("controls-part-0123456789abcdef-")
    assert name.endswith(".json")
    assert ctl.part_name(SEED, ("C1", "C2")) == name
    assert ctl.part_name(SEED, ("C1",)) != name
    assert ctl.part_name("0x" + "f" * 16, ("C1", "C2")) != name


def test_part_document_shape() -> None:
    doc = part("C1", "P1")
    assert doc["schema"] == "controls-part/1"
    assert doc["only"] == ["C1", "P1"]
    assert [r["id"] for r in doc["controls"]] == ["C1", "P1"]
    assert set(ctl.PART_KEYS) < set(doc)
    assert (doc["host"], doc["harness"], doc["image"]) == (HOST, HARNESS, IMAGE)
    # parts of one run may run on different hosts, harness commits and images (§11.2)
    assert {"host", "harness", "image"}.isdisjoint(ctl.PART_KEYS)


def test_merge_ignores_the_host_harness_and_image() -> None:
    other = part("C2", "C3", "P1")
    other["host"] = {"machine": {"provider": "elsewhere"}, "nonconforming": ["PC-MEM: low"]}
    other["harness"] = {**HARNESS, "commit": "b" * 40, "dirty": True}
    other["image"] = "ghcr.io/example/prover@sha256:" + "1" * 64
    merged = ctl.merge_parts({"a.json": part("C1"), "b.json": other})
    assert {"host", "harness", "image"}.isdisjoint(merged)
    assert [r["id"] for r in merged["controls"]] == SUITE  # type: ignore[attr-defined]


def test_seed_document_shape() -> None:
    doc = ctl.seed_document("run", "sha256:" + "0" * 64, SEED, "2026-11-09T10:00:00Z")
    assert doc == {"schema": "controls-seed/1", "run_id": "run",
                   "run_manifest_digest": "sha256:" + "0" * 64, "control_seed": SEED,
                   "drawn_at": "2026-11-09T10:00:00Z"}  # fmt: skip


def test_merge_restores_control_order_and_recomputes() -> None:
    a, b = part("P1", "C1"), part("C3", "C2")
    a["controls"] = [record("P1", "accepted"), record("C1")]
    a["only"] = ["P1", "C1"]
    merged = ctl.merge_parts({"b.json": b, "a.json": a})
    assert [r["id"] for r in merged["controls"]] == SUITE  # type: ignore[attr-defined]
    assert merged["summary"] == ctl.summary(merged["controls"])  # type: ignore[arg-type]
    assert merged["disclosure_pending"] is True
    single = ctl.controls_document(a["run_id"], SEED, None,
                                   [record("C1"), record("C2"), record("C3"),
                                    record("P1", "accepted")])  # fmt: skip
    assert merged == single


@pytest.mark.parametrize("key", ctl.PART_KEYS)
def test_merge_refuses_parts_that_differ(key: str) -> None:
    other = part("C2", "C3", **{key: {"different": True}})
    with pytest.raises(IProofsError, match=rf"b\.json differs from a\.json in {key}"):
        ctl.merge_parts({"a.json": part("C1", "P1"), "b.json": other})


def test_a_part_without_c3_or_p1_takes_the_perturbed_commitment_of_those_with_them() -> None:
    """C1 and C2 may run before W' is there (§10.5): their part records no perturbed
    commitment, and the merged document has the one C3's and P1's parts share."""
    made = {"commitment_id": "c" * 64, "model_digest": "sha256:" + "2" * 64}
    merged = ctl.merge_parts({"a.json": part("C1", "C2"),
                              "b.json": part("C3", perturbed_commitment=made),
                              "c.json": part("P1", perturbed_commitment=made)})  # fmt: skip
    assert merged["perturbed_commitment"] == made
    assert [r["id"] for r in merged["controls"]] == SUITE  # type: ignore[attr-defined]
    with pytest.raises(IProofsError, match="perturbed_commitment"):
        ctl.merge_parts({"a.json": part("C1", "C2"),
                         "b.json": part("C3", perturbed_commitment=made),
                         "c.json": part("P1")})  # fmt: skip


def test_merge_refuses_records_other_than_the_subset() -> None:
    bad = part("C1", "C2")
    bad["only"] = ["C1"]
    with pytest.raises(IProofsError, match="are not its subset"):
        ctl.merge_parts({"a.json": bad})


def test_merge_refuses_overlap_and_strangers() -> None:
    with pytest.raises(IProofsError, match=r"C2 is in both a\.json and b\.json"):
        ctl.merge_parts({"a.json": part("C1", "C2"), "b.json": part("C2", "P1")})
    with pytest.raises(IProofsError, match="C9: no such control"):
        ctl.merge_parts({"a.json": part(*SUITE), "b.json": part("C9")})
    with pytest.raises(IProofsError, match="no part given"):
        ctl.merge_parts({})


def test_any_disjoint_set_of_parts_merges() -> None:
    """§10.5: no part need cover the suite; the checks report a control no part ran as not
    run. A part of C4 alone merges after the suite's own controls."""
    merged = ctl.merge_parts({"a.json": part("C1"), "b.json": part("C4")})
    assert [r["id"] for r in merged["controls"]] == ["C1", "C4"]  # type: ignore[attr-defined]
