"""STANDARD.md §6.4: a re-verify's verdict meets Verify without weights only through a trace in
the run's own reverify/verify-trace/, never one a path leads to elsewhere."""

from pathlib import Path

import pytest

from iproofs.checks import Session, _traces
from iproofs.runview import RunView

IMAGE = "ghcr.io/x/y@sha256:" + "0" * 64
DIGEST = "sha256:" + "1" * 64


def session(run_dir: Path, trace: str) -> Session:
    run: dict[str, object] = {"run_id": run_dir.name}
    proofs = [{"proof_id": "req-0", "digest": DIGEST}]
    manifest: dict[str, object] = {"system": {"image": {"ref": IMAGE}}, "proofs": proofs}
    record: dict[str, object] = {
        "run_id": run_dir.name,
        "image": {"ref": IMAGE},
        "proofs": [
            {"proof_id": "req-0", "verdict": "accept", "proof_digest": DIGEST, "trace": trace}
        ],
    }
    return Session(RunView(run_dir, run, manifest, None, record), "r", None, "", True, None)


@pytest.mark.parametrize(
    ("trace", "counted"),
    [
        ("reverify/verify-trace/req-0.json", True),
        ("../2026-11-12-other-1/verify-trace/req-0.json", False),
        ("reverify/verify-trace/../../verify-trace/req-0.json", False),
        ("/tmp/req-0.json", False),
    ],
)
def test_trace_must_be_the_runs_own(tmp_path: Path, trace: str, counted: bool) -> None:
    s = session(tmp_path / "2026-11-12-run-1", trace)
    assert _traces(s) == {"req-0": trace if counted else None}
