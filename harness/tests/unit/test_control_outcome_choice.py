"""Which outcome a control records when its trials disagree, and how a failed control prove
is classified (STANDARD.md §6.2, §6.5)."""

from pathlib import Path

import pytest

from iproofs.controls import (
    LEVEL_TRIALS,
    Series,
    Verifier,
    VerifyCall,
    VerifyResult,
    control_record,
    disclosure_pending,
    level_control_record,
    prove_failure,
)
from iproofs.errors import ErrorKind, IProofsError


def call(trial: int, name: str = "C6") -> VerifyCall:
    return VerifyCall(name, trial, "c", (1,), (2,), Path("/nowhere"), ("a",), {})


TWIN = call(0, "twin")


def scripted(verdicts: dict[int, str | None]) -> Verifier:
    """A verifier that accepts twins and answers trial k with verdicts[k]; None raises."""

    def verify(c: VerifyCall) -> VerifyResult:
        if c.control_id == "twin":
            return VerifyResult("accept", 0, "ok", 0.1)
        verdict = verdicts[c.trial]
        if verdict is None:
            raise IProofsError(ErrorKind.ADAPTER, "verify exited 9", exit_code=9)
        return VerifyResult(verdict, 0 if verdict == "accept" else 1, verdict, 0.1)

    return verify


def test_an_accepted_trial_after_an_error_is_recorded_as_accepted() -> None:
    verify = scripted({0: None, 1: "accept", 2: "reject"})
    record = control_record("C6", lambda: [call(0), call(1), call(2)], lambda: [TWIN], verify)
    assert (record["outcome"], record["passed"]) == ("accepted", False)
    assert disclosure_pending([record]) is True


def test_a_decided_miss_wins_over_an_error() -> None:
    verify = scripted({0: None, 1: "no_verdict"})
    record = control_record("C6", lambda: [call(0), call(1)], lambda: [TWIN], verify)
    assert (record["outcome"], record["passed"]) == ("no_verdict", False)


def test_level_control_records_a_later_accepted_trial() -> None:
    verify = scripted({0: "no_verdict", 1: "accept", 2: "reject"})
    series = Series({}, lambda k: [call(k, "C2")])
    record = level_control_record("C2", [series], lambda: [TWIN], verify)
    assert (record["outcome"], record["passed"]) == ("accepted", False)
    assert disclosure_pending([record]) is True


def test_disclosure_pending_reads_every_trial() -> None:
    record = {"outcome": "no_verdict", "expected": ["rejected"],
              "trials": [{"outcome": "no_verdict"}, {"outcome": "accepted"}]}  # fmt: skip
    assert disclosure_pending([record]) is True
    record["expected"] = ["rejected", "accepted"]
    assert disclosure_pending([record]) is False


def test_a_build_failure_is_an_error_record_not_a_crash() -> None:
    def build() -> list[VerifyCall]:
        raise IProofsError(ErrorKind.ADAPTER, "mutation could not be written")

    record = control_record("C1", build, lambda: [TWIN], scripted({}))
    assert (record["outcome"], record["passed"]) == ("error", None)


def test_a_proof_changed_on_disk_still_fails_the_run() -> None:
    def build() -> list[VerifyCall]:
        raise IProofsError(ErrorKind.INTEGRITY, "proof digest changed")

    with pytest.raises(IProofsError) as caught:  # test_proof_digest.py
        control_record("C1", build, lambda: [TWIN], scripted({}))
    assert caught.value.kind is ErrorKind.INTEGRITY


def p1(prove: Series) -> dict[str, object]:
    return level_control_record("P1", [prove], lambda: [TWIN], scripted({}), side="prover",
                                trials=LEVEL_TRIALS)  # fmt: skip


def test_a_control_prove_with_no_proof_does_not_crash() -> None:
    record = p1(Series({}, lambda k: []))
    assert (record["outcome"], record["passed"]) == ("prover_failed", True)
    record = control_record("C1", list, lambda: [TWIN], scripted({}))
    assert (record["outcome"], record["passed"]) == ("error", None)


def test_timeout_and_oom_are_errors_not_prover_failures() -> None:
    for kind in (ErrorKind.TIMEOUT, ErrorKind.RESOURCE, ErrorKind.ENVIRONMENT):
        e = IProofsError(kind, "prove stopped", step="prove", exit_code=137)
        assert prove_failure(e)[0] == "error"

        def prove(k: int, err: IProofsError = e) -> list[VerifyCall]:
            raise err

        record = p1(Series({}, prove))
        assert (record["outcome"], record["passed"]) == ("error", None)
    after_exit_0 = IProofsError(ErrorKind.ADAPTER, "prove released no proof file", exit_code=0)
    assert prove_failure(after_exit_0)[0] == "error"


def test_a_prover_that_exits_nonzero_is_prover_failed() -> None:
    e = IProofsError(ErrorKind.ADAPTER, "prove exited 1", step="prove", exit_code=1,
                     last_lines=("[log] p258 end 0",))  # fmt: skip
    outcome, line = prove_failure(e)
    assert outcome == "prover_failed"
    assert line == "adapter: prove exited 1 | log: p258 end 0"
