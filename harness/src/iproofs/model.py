"""Frozen dataclasses for the documents code reads field by field: parse, validate, construct.
The documents in `TREES` have none.

Construction is generic: field types drive the conversion. Nested objects become nested
dataclasses, arrays become tuples, open maps become read-only mappings, enums become their
StrEnum. `from_tree` runs only on trees that `load` has validated.
"""

import dataclasses
import re
import types
import typing
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Self, Union, get_args, get_origin, get_type_hints

from iproofs.errors import ErrorKind, IProofsError
from iproofs.quantity import Grade, NullReason, Scope, SourceKind, Unit
from iproofs.schema import SchemaRegistry, load_document


def _convert(tp: Any, value: object) -> object:  # noqa: PLR0911 (one return per type kind)
    if value is None:
        return None
    origin = get_origin(tp)
    if origin in (Union, types.UnionType):
        options = [a for a in get_args(tp) if a is not type(None)]
        if len(options) == 1:
            return _convert(options[0], value)
        if not isinstance(value, dict):
            return value  # a primitive union such as `bool | str` ("not stated")
        return _convert(_pick_dataclass(options, value), value)
    if origin is tuple:
        item = get_args(tp)[0]
        assert isinstance(value, list)
        return tuple(_convert(item, v) for v in value)
    if origin in (Mapping, typing.Mapping):
        item = get_args(tp)[1]
        assert isinstance(value, dict)
        return types.MappingProxyType({k: _convert(item, v) for k, v in value.items()})
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        assert isinstance(value, dict)
        return _build(tp, value)
    if isinstance(tp, type) and issubclass(tp, StrEnum):
        assert isinstance(value, str)
        return tp(value)
    return value


def _pick_dataclass(options: list[Any], value: object) -> Any:
    """Choose the one dataclass whose fields fit the keys (for example Quantity | Statistic)."""
    assert isinstance(value, dict)
    keys = set(value)
    fitting = [
        c for c in options
        if dataclasses.is_dataclass(c)
        and keys <= {f.name for f in dataclasses.fields(c)}
        and {f.name for f in dataclasses.fields(c) if f.default is dataclasses.MISSING} <= keys
    ]  # fmt: skip
    if len(fitting) != 1:
        raise TypeError(f"cannot choose among {options} for keys {sorted(keys)}")
    return fitting[0]


_FIELD_TYPES: dict[type[Any], dict[str, Any]] = {}


def _build(cls: type[Any], tree: Mapping[str, object]) -> Any:
    if cls not in _FIELD_TYPES:
        hints = get_type_hints(cls)
        _FIELD_TYPES[cls] = {f.name: hints[f.name] for f in dataclasses.fields(cls)}
    fields = _FIELD_TYPES[cls]
    return cls(**{k: _convert(fields[k], v) for k, v in tree.items() if k in fields})


class Document:
    """Base for every model built from a validated tree."""

    __slots__ = ()

    @classmethod
    def from_tree(cls, tree: Mapping[str, object]) -> Self:
        built: Self = _build(cls, tree)
        return built


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Quality(Document):
    degraded: bool | None = None
    precision_substituted: bool | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Source(Document):
    kind: SourceKind
    ref: str
    inputs: tuple[str, ...] | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Pairs(Document):
    """INV-DERIVE-9 (STANDARD.md §12): the range of an overhead over every pair of repetitions."""

    n_system: int
    n_serving: int
    min: float | None
    max: float | None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Quantity(Document):
    value: float | None
    unit: Unit
    scope: Scope | None
    grade: Grade
    source: Source
    null_reason: NullReason | None
    quality: Quality | None = None
    note: str | None = None
    pairs: Pairs | None = None  # overheads only (v0.1's index)
    tier: str | None = None  # records stored before STANDARD.md only; nothing writes it (§12)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ClaimRef(Document):
    system: str
    configuration: str
    card_version: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Upstream(Document):
    repo: str
    commit: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ImageInput(Document):
    name: str
    url: str
    digest: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseCard(Document):
    system: str
    configuration: str
    card_version: int
    path: str
    digest: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SupersededRun(Document):
    run_id: str
    reason: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Release(Document):
    schema: str
    release: str
    reference_file: str
    rfc_commit: str
    harness_version: str
    runs: tuple[str, ...]
    superseded_runs: tuple[SupersededRun, ...]
    claim_cards: tuple[ReleaseCard, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SecurityNotion(Document):
    kind: str
    verifier: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SecurityModel(Document):
    assumption: str
    adversary: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReadQuote(Document):
    text: str
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReadAs(Document):
    """AGENTS.md rule 9, §4.4: a value that rests on our reading of the publisher's words: what
    we read and the quotes it rests on."""

    what: str
    quotes: tuple[ReadQuote, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Security(Document):
    notion: SecurityNotion
    level: str
    model: SecurityModel
    setup: str
    read_as: ReadAs | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PrecisionShape(Document):
    layers: int
    d_model: int
    d_mlp: int
    vocab: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ComputedPrecision(Document):
    """§4.2 #20: a weight format the publisher states and the model's shape, from which
    `iproofs.formats` computes the bits a weight takes."""

    format: str
    shape: PrecisionShape
    shape_source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class StatedPrecision(Document):
    """§4.2 #20: the proved precision the publisher states at the pin, its bits typed or
    computed from its format."""

    scope: str  # "all" (weights and activations) or "part" (weights only)
    bits: float | None = None
    computed: ComputedPrecision | None = None
    quote: str
    source: str
    read_as: ReadAs | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ZeroKnowledge(Document):
    claimed: bool | str  # bool, or the literal "not stated"
    hidden: str
    not_hidden: str
    status: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class CoveragePolicy(Document):
    kind: str
    detail: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Coverage(Document):
    phase: str
    unit: str
    tokens_covered: str
    operations: str
    policy: CoveragePolicy


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class BindingEdge(Document):
    edge: str
    state: str
    switch: str | None
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Binding(Document):
    edges: tuple[BindingEdge, ...] | None = None
    statement: str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class QualityGap(Document):
    metric: str
    value: str
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Review(Document):
    handle: str
    organisation: str
    date: str
    card_version: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ClaimCard(Document):
    schema: str
    system: str
    configuration: str
    card_version: int
    upstream: Upstream
    claim_class: str
    relation: str
    security: Security
    zero_knowledge: ZeroKnowledge
    assumptions: tuple[str, ...]
    coverage: Coverage
    binding: Binding | str  # or the literal "not stated"
    residual: tuple[str, ...]
    availability: str
    sources: Mapping[str, str]
    reviewed_by: tuple[Review, ...]
    relation_formal: str | None = None
    assumptions_not_stated: bool | None = None
    quality_gap: tuple[QualityGap, ...] | None = None
    forbidden_flags: tuple[str, ...] | None = None
    # §4.2 #20: what the publisher states at the pin, or "not stated"; absent while not read
    precision: StatedPrecision | str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ModelSource(Document):
    hub: str
    repo: str
    path: str | None = None  # hub "repository": toy test data inside this repository


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ModelFile(Document):
    path: str
    sha256: str
    bytes: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class TokenizerSource(Document):
    """The tokenizer file alone, from a second pinned repository (§3)."""

    hub: str
    repo: str
    revision: str
    file: ModelFile


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Licence(Document):
    name: str
    url: str
    gated: bool


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Parameters(Document):
    total: int
    active_per_token: int
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ModelSpec(Document):
    source: ModelSource
    revision: str
    files: tuple[ModelFile, ...]
    digest: str
    licence: Licence
    parameters: Parameters
    tokenizer_file: str
    vocab_size: int
    tokenizer_source: TokenizerSource | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class WeightBits(Document):
    """Bits per weight of the precision as proved, an asserted input (§4.2 #20).
    `bits` is typed for a `stated` basis and for a `computed` one, whose `method` `fetch-model`
    reruns on the listed files; for `file_size` the loader computes it."""

    basis: str  # "stated", "file_size" or "computed"
    covers: str  # "all" or "part" of the active weights (§4.2 #20)
    source: str
    bits: float | None = None
    files: tuple[str, ...] | None = None
    method: str | None = None  # `computed` only: "gguf-active-mean/1"
    note: str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Precision(Document):
    served: str
    proved: str
    alternatives: tuple[str, ...] | None = None
    weight_bits: WeightBits | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class LengthRule(Document):
    prompt_tokens: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Prompts(Document):
    generator: str
    corpus_digest: str
    count: int
    length_rule: LengthRule


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Shape(Document):
    prompt_tokens: int
    output_tokens: int
    batch_size: int
    batches_per_session: int
    context_window: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Decoding(Document):
    rule: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Workload(Document):
    schema: str
    id: str
    version: int
    division: str
    model: ModelSpec
    precision: Precision
    prompts: Prompts
    shape: Shape
    decoding: Decoding
    phase: str
    systems: tuple[str, ...]
    claim_class: str | None = None
    notes: str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Normalisation(Document):
    unicode: str
    newlines: str
    strip_bom: bool


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class CorpusText(Document):
    id: str
    source_url: str
    licence: str
    sha256: str
    bytes: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Corpus(Document):
    schema: str
    normalisation: Normalisation
    texts: tuple[CorpusText, ...]


Verdict = Literal["accept", "reject", "no_verdict", "invalid_call"]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Phase(Document):
    name: str
    seconds: float


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Sizes(Document):
    verifier_bytes: int
    prover_bytes: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ProofEntry(Document):
    proof_id: str
    request_index: int
    parts: tuple[str, ...]
    claimed_output: tuple[int, ...]
    tokens_covered: int | None = None
    proved_prompt: tuple[int, ...] | None = None  # §3.2: the prompt the proof's statement holds


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class AdapterOut(Document):
    """/io/out.json (schema/adapter-out/1); fields beyond the common ones depend on `subcommand`."""

    schema: str
    contract: str
    subcommand: str
    phases: tuple[Phase, ...]
    warnings: tuple[str, ...]
    system: str | None = None
    upstream_commit: str | None = None
    image_inputs: tuple[ImageInput, ...] | None = None
    workloads: tuple[str, ...] | None = None
    profile: str | None = None
    contract_versions: tuple[str, ...] | None = None
    ready: bool | None = None
    log_files: tuple[str, ...] | None = None
    commitment_id: str | None = None
    verifier_files: tuple[str, ...] | None = None
    prover_files: tuple[str, ...] | None = None
    sizes: Sizes | None = None
    proofs: tuple[ProofEntry, ...] | None = None
    binding_report: str | None = None
    verdict: Verdict | None = None
    policy: str | None = None
    raw_exit_code: int | None = None
    raw_last_line: str | None = None
    seconds: float | None = None
    adapter_commit: str | None = None  # info, §11.1
    adapter_dirty: bool | None = None
    optional_subcommands: tuple[str, ...] | None = None  # info
    mutate_reply_digest: str | None = None  # info, the module C1 keys on (§11.1)
    perturbation: Mapping[str, object] | None = None  # perturb, §6.2
    mutated: Mapping[str, object] | None = None  # mutate_reply, §6.2
    kernels: Mapping[str, object] | None = None  # commit and prove: a device-kernel store
    converted_digest: str | None = None  # commit, §6.2: W as committed, made on the GPUs


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class FailedAnswer(Document):
    """§6.2: a prove that exits 0 and answers the request "failed", as the system
    documents it; `match` finds it in a trial's line, its group `requests` the request indices."""

    match: str
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class P1Refusals(Document):
    """§6.2: the prover's stop names that mean "the weights are not the committed
    ones", as the system's documentation at the pinned commit gives them."""

    stops: tuple[str, ...]
    source: str
    failed_answer: FailedAnswer | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class StartTokenSource(Document):
    """§3.2: the line of the upstream repository at the pin that fixes a start token."""

    file: str
    line: int
    quote: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class StartToken(Document):
    """§3.2: a start token the system's verifier requires, with its upstream source."""

    id: int
    source: StartTokenSource


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class EndTokens(Document):
    """§3.1: the model's end tokens at which the system's documented reply writer ends a reply,
    with the upstream line at the pin that names them."""

    ids: tuple[int, ...]
    source: StartTokenSource


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class UpstreamSpec(Document):
    repo: str
    url: str
    commit: str
    tag: str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ImageSpec(Document):
    repository: str
    digest: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Engine(Document):
    name: str
    version: str
    image: str
    commit: str | None = None  # the source commit (the image's VLLM_BUILD_COMMIT)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Maintainer(Document):
    handle: str
    organisation: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PrecisionSubstitution(Document):
    reason: str
    source: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReferenceWorkload(Document):
    id: str
    precision_used: str
    precision_substitution: PrecisionSubstitution | None
    engine_args: tuple[str, ...]
    load_point: str | None = None  # §4.5, serve role only: matched | high
    gpus: int | None = None  # §4.5: the serving profile's GPU count
    batch_size: int | None = None  # §4.5: the high-load batch
    batches_per_session_run: int | None = None  # §4.5: a lengthened session


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PartNotRead(Document):
    part: str
    reason: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class VerifyReads(Document):
    """The parts the verifier reads, when some part is not read (§6.2)."""

    read: tuple[str, ...]
    not_read: tuple[PartNotRead, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ProofsSpec(Document):
    granularity: str
    tokens_covered: str
    verify_reads: str | VerifyReads | None = None  # "all", or absent: every part is read


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SystemIdentity(Document):
    """The prover identity a row is at (STANDARD.md §5.1, §11.1): `iproofs identity RUN_DIR`."""

    session: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class System(Document):
    schema: str
    name: str
    kind: str
    contract: str
    workloads: tuple[str | ReferenceWorkload, ...]
    deterministic_proofs: bool
    incremental_proofs: bool
    forbidden_flags: tuple[str, ...]
    p1_refusals: P1Refusals | None = None
    upstream: UpstreamSpec | None = None
    image: ImageSpec | None = None
    reference_role: str | None = None
    engine: Engine | None = None
    maintainers: tuple[Maintainer, ...] | None = None
    profile: str | None = None
    max_proof_parts: int | None = None
    max_proof_bytes: int | None = None
    proofs: ProofsSpec | None = None
    base: ImageSpec | None = None  # the prover base image (§11.1)
    identity: SystemIdentity | None = None
    w_prime: str | None = None  # the W' model digest `perturb` must reach (§6.2)
    generation_phase: str | None = None  # the prove phase that generates the reply (§4.3)
    fixed_phases: tuple[str, ...] | None = None  # the prove phases of the prover's start (§4.3)
    start_token: StartToken | None = None  # the documented start token of its prompts (§3.2)
    end_tokens: EndTokens | None = None  # the end tokens its reply writer ends a reply at (§3.1)
    earlier_version_of: str | None = None  # the system of the prover's current version (§9)

    @property
    def base_ref(self) -> str | None:
        return f"{self.base.repository}@{self.base.digest}" if self.base else None

    def workload_ids(self) -> tuple[str, ...]:
        return tuple(w if isinstance(w, str) else w.id for w in self.workloads)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class GpuSpec(Document):
    model: str
    form_factor: str
    count: int
    memory_mib_min: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ProverCpu(Document):
    logical_cpus_on_gpu_numa_node: int
    logical_cpus_total_min: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Disk(Document):
    type: str
    free_gib_min: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class OsSpec(Document):
    id: str
    version_id: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ContainerRuntime(Document):
    docker_engine_min: str
    nvidia_container_toolkit_min: str
    cgroup_driver: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class HostedRuntime(Document):
    """§4.6: the provider starts the adapter image, the harness runs in it."""

    kind: Literal["hosted"]
    cgroup_version: Literal["2"]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ProverProfile(Document):
    kind: str
    gpu: GpuSpec | None
    cpu: ProverCpu
    host_memory_gib_min: int
    disk: Disk
    os: OsSpec
    kernel_min: str
    driver: str
    container_runtime: ContainerRuntime | HostedRuntime
    cost: str | None = None  # the basis of `costs` that priced it (v0.1 and v1.0 only)

    @property
    def serving(self) -> bool:
        """§4.6: a serving profile, for `reference_role: serve` systems only."""
        return self.kind == "serving"


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingProfile(ProverProfile):
    """§4.6: a profile of `kind: serving`, binding `gpu.count` GPUs for production
    serving (§4.5). `pairs_with` names the prover profiles on its GPU model and tells it from
    a prover profile when read; it sets nothing."""

    gpu: GpuSpec
    pairs_with: tuple[str, ...]
    shm_gib_min: int | None = None  # §4.6 PC-SHM


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class VerifierCpu(Document):
    logical_cpus: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Emulation(Document):
    allowed_on: tuple[str, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class VerifierProfile(Document):
    kind: str
    gpu: None
    cpu: VerifierCpu
    host_memory_gib: int
    emulation: Emulation


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PriceReading(Document):
    provider: str
    url: str
    offer: str
    list_price_usd_per_hour: float
    gpus: int


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Cost(Document):
    """A price basis of the reference files of v0.1 and v1.0, which their stored runs priced
    themselves from; STANDARD.md §4.6 reads no price."""

    price_per_gpu_hour_usd: Quantity
    basis: str
    providers: tuple[str, ...]
    date: str
    priced: tuple[str, ...]
    not_priced: tuple[str, ...]
    readings: tuple[PriceReading, ...] | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReferenceFile(Document):
    schema: str
    release: str
    profiles: Mapping[str, ProverProfile | ServingProfile | VerifierProfile]
    cost: Cost | None = None  # v0.1 and v1.0 only (Cost)
    costs: Mapping[str, Cost] | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PerturbedCommitmentRecord(Document):
    """`perturbed-commitment/1`, the C3 and P1 commitment of one workload (§6.2)."""

    schema: str
    release: str
    system: str
    workload: Mapping[str, object]
    source_model_digest: str
    model_digest: str
    perturbation: Mapping[str, object]
    commitment: Mapping[str, object]
    image: str
    harness_version: str
    change: str | None = None  # §6.2: the level's change, applied by the adapter
    raw: tuple[Mapping[str, object], ...] | None = None  # upstream's output, by digest (§5.2)


# ---------------------------------------------------------------- site-facts/1 (§12)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SiteInfo(Document):
    licence: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ModelFacts(Document):
    name: str
    precision_words: Mapping[str, str] | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class LicenceFacts(Document):
    name: str
    url: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReasonSource(Document):
    """§1.4: the fact that sets a system's reason, in words, and where it is read."""

    words: str
    url: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class StatusFacts(Document):
    state: str
    last_push: str | None = None
    source: str | None = None
    retrieved: str | None = None
    quote: str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PublisherFacts(Document):
    """Who publishes a system, as its card names them: an organisation by its name and its mark
    (a file under web/app/public/, its source recorded), or one person by their GitHub account."""

    name: str
    kind: str  # organisation | person
    handle: str | None = None  # a person's GitHub account, as the repository's path names it
    mark: str | None = None  # an organisation's mark, a file under web/app/public/
    mark_source: str | None = None  # where the mark was taken from


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class PinFacts(Document):
    """A row that runs a change to the publisher's code (§12)."""

    pull: int
    url: str
    merged: bool
    by_owner: bool
    upstream_commit: str
    upstream_outcome: str
    record: str | None = None


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class GenerationFacts(Document):
    """How a system generates its replies in a phase of its own (§4.3)."""

    words: str
    quote: str
    url: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class RowFacts(Document):
    name: str
    technique: str | None = None
    kind_words: str | None = None
    models: tuple[str, ...] | None = None
    code: str | None = None
    licence: LicenceFacts | None = None
    status: StatusFacts | None = None
    overview_workload: str | None = None
    reason: str | None = None  # §1.4: why a system has no row on the board
    pin: PinFacts | None = None
    generation: GenerationFacts | None = None
    reason_source: ReasonSource | None = None  # §1.4
    paper: str | None = None  # the publisher's paper, at the row's pinned commit (2026-11-16)
    publisher: PublisherFacts | None = None  # who publishes it, on its card (web/DEPTH.md)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Organisation(Document):
    name: str
    url: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Member(Document):
    name: str
    url: str
    mark: str | None = None  # a file under web/, given with the organisation's permission


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Credit(Document):
    """Who builds the site (every page's footer) and its members, each once it has agreed."""

    builder: Organisation
    lead: Organisation
    members: tuple[Member, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class SiteFacts(Document):
    """`site-facts/1`, the display facts no harness record holds (`web/content/facts.json`)."""

    schema: str
    site: SiteInfo
    credit: Credit
    gpus: Mapping[str, str]
    models: Mapping[str, ModelFacts]
    rows: Mapping[str, RowFacts]


# ---------------------------------------------------------------- serving-model/1 (§4.5)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingRelease(Document):
    hub: str
    repo: str
    revision: str
    gated: bool


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingPublisher(Document):
    name: str
    release: ServingRelease


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseStatement(Document):
    quote: str
    url: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingPrecision(Document):
    name: str
    statement: str
    release_statement: ReleaseStatement | str  # or "not stated"
    chosen_by: str
    sources: tuple[str, ...]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingRepo(Document):
    hub: str
    repo: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingFile(Document):
    path: str
    sha256: str
    bytes: int
    storage: str  # git | lfs
    publisher_blob: str
    source: str | None = None  # mirror (default) | publisher


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingShape(Document):
    layers: int
    attention_heads: int
    kv_heads: int
    head_dim: int
    kv_dtype: str


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingFiles(Document):
    source: ServingRepo
    revision: str
    files: tuple[ServingFile, ...]
    digest: str
    licence: Licence
    vocab_size: int
    shape: ServingShape


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ServingModel(Document):
    """`serving-model/1`: the publisher's release production serving runs (§4.5),
    pinned by an ungated byte-identical copy (§4.5; SM-1 to SM-3)."""

    schema: str
    id: str
    version: int
    workloads: tuple[str, ...]
    publisher: ServingPublisher
    precision: ServingPrecision
    model: ServingFiles


# Documents with no dataclass: the harness writes them, or reads them, as validated trees, so
# their schema is their one definition.
TREES = frozenset(
    {
        "adapter-job/1",
        "beacon/1",
        "fidelity-run/1",
        "properties/1",
        "properties/2",
        "proof-build/1",
        "published/1",
        "board/1",
        "board/2",
        "controls/1",
        "controls-part/1",
        "controls-seed/1",
        "fidelity/1",
        "level/1",
        "manifest/1",
        "plan/1",
        "refusal/1",
        "release-index/1",
        "reverify/1",
        "rung-plan/1",
        "run/1",
        "setup/1",
        "teacher-forced/1",
        "teacher-forced-run/1",
        "top-token-run/1",
        "verifier-trial/1",
        "verify-trace/1",
    }
)

MODELS: dict[tuple[str, str], type[Any]] = {
    ("quantity/1", "#/$defs/quantityCore"): Quantity,
    ("quantity/1", "#/$defs/source"): Source,
    ("quantity/1", "#/$defs/quantityCore/properties/quality"): Quality,
    ("quantity/1", "#/$defs/quantityCore/properties/pairs"): Pairs,
    ("release/1", "#"): Release,
    ("release/1", "#/$defs/card"): ReleaseCard,
    ("release/1", "#/properties/superseded_runs/items"): SupersededRun,
    ("claim/1", "#"): ClaimCard,
    ("claim/1", "#/properties/upstream"): Upstream,
    ("claim/1", "#/properties/security"): Security,
    ("claim/1", "#/properties/security/properties/notion"): SecurityNotion,
    ("claim/1", "#/properties/security/properties/model"): SecurityModel,
    ("claim/1", "#/$defs/readAs"): ReadAs,
    ("claim/1", "#/$defs/readAs/properties/quotes/items"): ReadQuote,
    ("claim/1", "#/properties/zero_knowledge"): ZeroKnowledge,
    ("claim/1", "#/properties/coverage"): Coverage,
    ("claim/1", "#/properties/coverage/properties/policy"): CoveragePolicy,
    ("claim/1", "#/properties/binding/anyOf/1"): Binding,
    ("claim/1", "#/$defs/edge"): BindingEdge,
    ("claim/1", "#/properties/quality_gap/items"): QualityGap,
    ("claim/1", "#/properties/reviewed_by/items"): Review,
    ("workload/1", "#"): Workload,
    ("workload/1", "#/properties/model"): ModelSpec,
    ("workload/1", "#/properties/model/properties/source"): ModelSource,
    ("workload/1", "#/properties/model/properties/files/items"): ModelFile,
    ("workload/1", "#/properties/model/properties/tokenizer_source"): TokenizerSource,
    ("workload/1", "#/properties/model/properties/tokenizer_source/properties/file"): ModelFile,
    ("workload/1", "#/properties/model/properties/licence"): Licence,
    ("workload/1", "#/properties/model/properties/parameters"): Parameters,
    ("workload/1", "#/properties/precision"): Precision,
    ("workload/1", "#/properties/precision/properties/weight_bits"): WeightBits,
    ("workload/1", "#/properties/prompts"): Prompts,
    ("workload/1", "#/properties/prompts/properties/length_rule"): LengthRule,
    ("workload/1", "#/properties/shape"): Shape,
    ("workload/1", "#/properties/decoding"): Decoding,
    ("corpus/1", "#"): Corpus,
    ("corpus/1", "#/properties/normalisation"): Normalisation,
    ("corpus/1", "#/properties/texts/items"): CorpusText,
    ("adapter-out/1", "#"): AdapterOut,
    ("adapter-out/1", "#/properties/phases/items"): Phase,
    ("adapter-out/1", "#/properties/image_inputs/items"): ImageInput,
    ("adapter-out/1", "#/properties/sizes"): Sizes,
    ("adapter-out/1", "#/$defs/proof"): ProofEntry,
    ("system/1", "#"): System,
    ("system/1", "#/properties/upstream"): UpstreamSpec,
    ("system/1", "#/properties/image"): ImageSpec,
    ("system/1", "#/properties/base"): ImageSpec,
    ("system/1", "#/properties/identity"): SystemIdentity,
    ("system/1", "#/properties/engine"): Engine,
    ("system/1", "#/properties/maintainers/items"): Maintainer,
    ("system/1", "#/properties/workloads/items/anyOf/1"): ReferenceWorkload,
    (
        "system/1",
        "#/properties/workloads/items/anyOf/1/properties/precision_substitution/anyOf/1",
    ): PrecisionSubstitution,
    ("system/1", "#/properties/proofs"): ProofsSpec,
    ("reference/1", "#"): ReferenceFile,
    ("reference/1", "#/$defs/prover"): ProverProfile,
    ("reference/1", "#/$defs/serving"): ServingProfile,
    ("reference/1", "#/$defs/gpu"): GpuSpec,
    ("reference/1", "#/$defs/prover/properties/cpu"): ProverCpu,
    ("reference/1", "#/$defs/prover/properties/disk"): Disk,
    ("reference/1", "#/$defs/prover/properties/os"): OsSpec,
    ("reference/1", "#/$defs/prover/properties/container_runtime/anyOf/0"): ContainerRuntime,
    ("reference/1", "#/$defs/prover/properties/container_runtime/anyOf/1"): HostedRuntime,
    ("reference/1", "#/$defs/verifier"): VerifierProfile,
    ("reference/1", "#/$defs/verifier/properties/cpu"): VerifierCpu,
    ("reference/1", "#/$defs/verifier/properties/emulation"): Emulation,
    ("reference/1", "#/$defs/cost"): Cost,
    ("reference/1", "#/$defs/cost/properties/readings/items"): PriceReading,
    ("perturbed-commitment/1", "#"): PerturbedCommitmentRecord,
    ("site-facts/1", "#"): SiteFacts,
    ("site-facts/1", "#/properties/site"): SiteInfo,
    ("site-facts/1", "#/properties/credit"): Credit,
    ("site-facts/1", "#/$defs/organisation"): Organisation,
    ("site-facts/1", "#/$defs/member"): Member,
    ("site-facts/1", "#/$defs/model"): ModelFacts,
    ("site-facts/1", "#/$defs/row"): RowFacts,
    ("site-facts/1", "#/$defs/row/properties/licence"): LicenceFacts,
    ("site-facts/1", "#/$defs/row/properties/status"): StatusFacts,
    ("site-facts/1", "#/$defs/row/properties/pin"): PinFacts,
    ("site-facts/1", "#/$defs/row/properties/generation"): GenerationFacts,
    ("site-facts/1", "#/$defs/row/properties/reason_source"): ReasonSource,
    ("serving-model/1", "#"): ServingModel,
    ("serving-model/1", "#/properties/publisher"): ServingPublisher,
    ("serving-model/1", "#/properties/publisher/properties/release"): ServingRelease,
    ("serving-model/1", "#/properties/precision"): ServingPrecision,
    (
        "serving-model/1",
        "#/properties/precision/properties/release_statement/anyOf/1",
    ): ReleaseStatement,
    ("serving-model/1", "#/properties/model"): ServingFiles,
    ("serving-model/1", "#/properties/model/properties/source"): ServingRepo,
    ("serving-model/1", "#/properties/model/properties/files/items"): ServingFile,
    ("serving-model/1", "#/properties/model/properties/licence"): Licence,
    ("serving-model/1", "#/properties/model/properties/shape"): ServingShape,
}


def model_for(schema_id: str) -> type[Document]:
    for (sid, pointer), cls in MODELS.items():
        if sid == schema_id and pointer == "#":
            return cls
    raise IProofsError(ErrorKind.INTERNAL, f'no model registered for schema "{schema_id}"')


def load(path: Path, registry: SchemaRegistry) -> Document:
    """Parse, validate against the document's own schema, then construct its model."""
    schema_id, tree = load_document(path, registry)
    return model_for(schema_id).from_tree(tree)


def load_reference(release: str, root: Path, registry: SchemaRegistry) -> ReferenceFile:
    """Load `reference/<release>.yaml` (§4.6)."""
    path = root / "reference" / f"{release}.yaml"
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"no reference file {path} for release {release!r}")
    ref = load(path, registry)
    if not isinstance(ref, ReferenceFile) or ref.release != release:
        raise IProofsError(ErrorKind.CONFIG, f"{path}: not the reference file of {release!r}")
    wrong = [p for name, profile in sorted(ref.profiles.items())
             if (p := prover_count_problem(name, profile)) is not None]  # fmt: skip
    if wrong:
        raise IProofsError(ErrorKind.CONFIG, f"{path}: {wrong[0]}")
    return ref


PROVER_COUNT_ID = re.compile(r"^prover-[a-z0-9]+x([0-9]+)(-|$)")


def prover_count_problem(name: str, profile: object) -> str | None:
    """§4.6: a prover profile binds one GPU unless its publisher documents the rung's model only
    on several; a count above 1 is then in its id, `prover-<gpu>x<count>-...`, which
    docs/runbooks/hf-job.sh binds from the id alone. None when the id and the count agree."""
    if not isinstance(profile, ProverProfile) or profile.kind != "prover" or profile.gpu is None:
        return None
    found = PROVER_COUNT_ID.match(name)
    named = int(found.group(1)) if found else 1
    if named != profile.gpu.count or (found is not None and named == 1):
        return (f"prover profile {name} binds {profile.gpu.count} GPU(s); a count above 1 is "
                f"in its id as x<count>, one GPU none (§4.6)")  # fmt: skip
    return None


def card_path(root: Path, system: str, configuration: str) -> Path | None:
    """The card for a configuration: `claims/<configuration>.yaml`, else a single `claim.yaml`."""
    multi = root / "systems" / system / "claims" / f"{configuration}.yaml"
    single = root / "systems" / system / "claim.yaml"
    return multi if multi.is_file() else single if single.is_file() else None
