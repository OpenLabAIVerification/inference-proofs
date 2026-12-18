"""Labelled quantity vocabularies and single-document checks (STANDARD.md §12).

The enums mirror schema/quantity/1.schema.json; a test keeps them equal.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from iproofs.errors import ErrorKind, IProofsError


class Unit(StrEnum):
    S = "s"
    NS = "ns"
    B = "B"
    MIB = "MiB"
    J = "J"
    COUNT = "count"
    TOKEN = "token"
    TOKEN_PER_S = "token/s"
    S_PER_TOKEN = "s/token"
    B_PER_TOKEN = "B/token"
    B_PER_BIT_TOKEN = "B/bit_token"
    USD = "USD"
    USD_PER_1K_TOKEN = "USD/1k_token"
    USD_PER_GPU_HOUR = "USD/gpu_hour"
    PERCENT = "%"
    PARAM_TOKEN_PER_S = "param_token/s"
    S_PER_BIT_TOKEN = "s/bit_token"
    GPU_S_PER_TOKEN = "gpu_s/token"
    BIT_PER_WEIGHT = "bit/weight"
    RATIO = "ratio"
    # figures per request, the unit a system releases proofs for (§6.1)
    TOKEN_PER_REQUEST = "token/request"
    GPU_S_PER_REQUEST = "gpu_s/request"
    USD_PER_REQUEST = "USD/request"
    B_PER_REQUEST = "B/request"
    S_PER_REQUEST = "s/request"
    # the serving ladder's rate (§4.5) and the KL detail (§7.5)
    REQUEST_PER_GPU_S = "request/gpu_s"
    NAT_PER_TOKEN = "nat/token"
    # the request's reply tokens over the held seconds per reply (§4.2)
    TOKEN_PER_GPU_S = "token/gpu_s"
    # a setup run's GPU time: its bound GPUs times its wall seconds (iproofs.setups)
    GPU_S = "gpu_s"
    # device use (§4.2 #12)
    CPU_S_PER_REQUEST = "cpu_s/request"
    GIB = "GiB"


class Scope(StrEnum):
    SETUP = "setup"
    COMMIT = "commit"
    # stored records only: no figure is measured at this scope since §4.8 (G4 still recomputes
    # the stored ones)
    PROVE_STEADY = "prove.steady"
    PROVE_SESSION = "prove.session"
    WHOLE_WALL = "whole_wall"
    VERIFY = "verify"
    VERIFY_SINGLE_THREAD = "verify.single_thread"
    PRIMITIVE = "primitive"
    # the serving baseline at full load (§4.5)
    SERVE_FULL_LOAD = "serve.full_load"


class Grade(StrEnum):
    MEASURED = "measured"
    DERIVED = "derived"
    ASSERTED = "asserted"


class SourceKind(StrEnum):
    HARNESS = "harness"
    ADAPTER = "adapter"
    DERIVATION = "derivation"
    UPSTREAM = "upstream"
    REFERENCE_FILE = "reference_file"


class NullReason(StrEnum):
    NOT_EXTERNALLY_OBSERVABLE = "not_externally_observable"
    FEWER_THAN_TWO_PROOFS = "fewer_than_two_proofs"
    NOT_APPLICABLE = "not_applicable"
    STEP_FAILED = "step_failed"
    NOT_MEASURABLE_ON_PROFILE = "not_measurable_on_profile"
    MISSING_INPUT = "missing_input"
    # a session that reused a setup (iproofs.setups): its commit step only checked the setup's
    # state, so its commit and whole-wall seconds would leave the setup's own time out
    SETUP_REUSED = "setup_reused"


# INV-QTY-3: these units are time-based and require a scope.
TIME_UNITS = frozenset({
    Unit.S, Unit.NS, Unit.TOKEN_PER_S, Unit.S_PER_TOKEN,
    Unit.USD, Unit.USD_PER_1K_TOKEN, Unit.PARAM_TOKEN_PER_S, Unit.S_PER_BIT_TOKEN,
    Unit.GPU_S_PER_TOKEN, Unit.GPU_S_PER_REQUEST, Unit.USD_PER_REQUEST, Unit.S_PER_REQUEST,
    Unit.REQUEST_PER_GPU_S, Unit.TOKEN_PER_GPU_S, Unit.GPU_S, Unit.CPU_S_PER_REQUEST,
})  # fmt: skip


def statistic_problems(q: Mapping[str, object]) -> list[str]:
    """INV-QTY-8 checks the schema cannot express: value equals stats.mean."""
    stats = q.get("stats")
    if not isinstance(stats, Mapping):
        return []
    if q.get("value") != stats.get("mean"):
        return [f"INV-QTY-8: value {q.get('value')!r} != stats.mean {stats.get('mean')!r}"]
    return []


# ---------------------------------------------------------------- claim class (§4.4)

CLAIM_CLASS_TOKENS = (
    ("next-token", "greedy-continuation", "segment-grid", "other"),  # <output>
    ("exact-match", "tolerance", "other"),  # <policy>
    ("committed-weights", "public-weights", "other"),  # <weights>
)


@dataclass(frozen=True, slots=True)
class ClaimClass:
    """`<output>/<policy>/<weights>`: a filter key, not a security statement (§4.4)."""

    output: str
    policy: str
    weights: str

    def __str__(self) -> str:
        return f"{self.output}/{self.policy}/{self.weights}"


def parse_claim_class(s: str) -> ClaimClass:
    parts = s.split("/")
    ok = len(parts) == 3 and all(
        p in allowed for p, allowed in zip(parts, CLAIM_CLASS_TOKENS, strict=False)
    )
    if not ok:
        raise IProofsError(ErrorKind.CONFIG, f"{s!r} is not a claim_class")
    return ClaimClass(parts[0], parts[1], parts[2])


def check_closed_division(division: str, workload_class: str | None, card_class: str) -> None:
    """A closed v0.x workload admits only cards with its exact class."""
    if division == "closed" and str(parse_claim_class(card_class)) != workload_class:
        raise IProofsError(
            ErrorKind.CONFIG,
            f"closed workload fixes claim_class {workload_class!r}; the card has "
            f"{card_class!r} (run it in an open workload)",
        )
