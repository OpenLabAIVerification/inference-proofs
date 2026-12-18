"""Validation checks behind the repository gates (STANDARD.md §13)."""

import copy
import dataclasses
import re
from collections.abc import Callable, Iterable, Mapping
from functools import lru_cache
from pathlib import Path

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import Binding, ClaimCard, ClaimRef, System, card_path, load
from iproofs.schema import SchemaRegistry, parse_tree

NOT_STATED = "not stated"


@dataclasses.dataclass(frozen=True, slots=True)
class Finding:
    """One gate failure, one line: `<gate> <path>[#pointer] <rule>: <message> (fix: <hint>)`."""

    gate: str
    path: str
    rule: str
    message: str
    kind: ErrorKind
    pointer: str = ""
    hint: str = ""
    warning: bool = False  # printed, but does not fail the gate

    def path_and_line(self) -> tuple[str, int | None]:
        """The file and, for a gate that names a line of it (`file:12`), that line number."""
        m = re.fullmatch(r"(.+):(\d+)", self.path)
        return (m.group(1), int(m.group(2))) if m else (self.path, None)

    def line(self) -> str:
        where = f"{self.path}#{self.pointer}" if self.pointer else self.path
        fix = f" (fix: {self.hint})" if self.hint else ""
        level = "warning: " if self.warning else ""
        return f"{level}{self.gate} {where} {self.rule}: {self.message}{fix}"


# Card fields that state a fact about the system and so need a source (§4.4).
SOURCED_FIELDS = (
    "relation",
    "relation_formal",
    "security/notion",
    "security/level",
    "security/model",
    "security/setup",
    "zero_knowledge",
    "assumptions",
    "coverage",
    "binding",
    "residual",
    "availability",
    "forbidden_flags",
)


def _not_stated(value: object) -> bool:
    """True when every leaf of `value` says the documentation is silent."""
    if value is None or value in (NOT_STATED, "not_stated"):
        return True
    if isinstance(value, Mapping):
        return all(_not_stated(v) for v in value.values())
    if isinstance(value, list | tuple):
        return all(_not_stated(v) for v in value)
    return False


def _at(tree: Mapping[str, object], path: str) -> object:
    node: object = tree
    for part in path.split("/"):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return node


def check_claim(path: Path, root: Path, registry: SchemaRegistry) -> list[Finding]:
    """The claim card (§4.4), in order: schema, sources at the pin, pin, forbidden flags."""
    rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
    try:
        card = load(path, registry)
    except IProofsError as e:
        return [Finding("G2", rel, "SCHEMA", e.message, e.kind)]
    if not isinstance(card, ClaimCard):
        return [Finding("G2", rel, "SCHEMA", "not a claim card", ErrorKind.CONFIG)]
    tree = parse_tree(path)  # raw tree: source completeness looks at fields as written
    found: list[Finding] = []
    commit = card.upstream.commit
    for field in SOURCED_FIELDS:  # INV-CLAIM-3
        key = field.replace("/", ".")
        if not _not_stated(_at(tree, field)) and key not in card.sources:
            found.append(
                Finding(
                    "G2",
                    rel,
                    "INV-CLAIM-3",
                    f"{key} has no entry in sources",
                    ErrorKind.INTEGRITY,
                    f"/{field}",
                    "link the upstream documentation at the pinned commit",
                )
            )
    refs = [(f"/sources/{k}", v) for k, v in card.sources.items()]
    gaps = card.quality_gap or ()
    refs += [(f"/quality_gap/{i}/source", g.source) for i, g in enumerate(gaps)]
    if isinstance(card.binding, Binding):
        edges = card.binding.edges or ()
        refs += [(f"/binding/edges/{i}/source", e.source) for i, e in enumerate(edges)]
    if card.relation_formal and card.relation_formal != NOT_STATED:
        refs.append(("/relation_formal", card.relation_formal))
    for pointer, ref in refs:
        if commit not in ref:  # the card's own pin, never any other 40-hex path
            found.append(
                Finding(
                    "G2",
                    rel,
                    "INV-CLAIM-3",
                    f"source {ref!r} is not at {commit}",
                    ErrorKind.INTEGRITY,
                    pointer,
                )
            )
    system_file = root / "systems" / card.system / "system.yaml"
    if not system_file.is_file():
        found.append(
            Finding(
                "G2",
                rel,
                "CLAIM-SYSTEM",
                f"systems/{card.system}/system.yaml does not exist",
                ErrorKind.CONFIG,
                "/system",
            )
        )
        return found
    system = load(system_file, registry)
    assert isinstance(system, System)
    if system.upstream is None or system.upstream.commit != commit:
        pinned = system.upstream.commit if system.upstream else None
        found.append(
            Finding(
                "G2",
                rel,
                "CLAIM-PIN",
                f"upstream.commit {commit} != system.yaml {pinned}",
                ErrorKind.INTEGRITY,
                "/upstream/commit",
            )
        )
    extra = sorted(set(card.forbidden_flags or ()) - set(system.forbidden_flags))
    if extra:  # INV-CLAIM-4
        found.append(
            Finding(
                "G2",
                rel,
                "INV-CLAIM-4",
                f"forbidden_flags {extra} are not in system.yaml forbidden_flags",
                ErrorKind.CONFIG,
                "/forbidden_flags",
            )
        )
    return found


def check_run_claim(
    claim: ClaimRef, root: Path, registry: SchemaRegistry, where: str
) -> list[Finding]:
    """A run's manifest `claim` resolves to an existing card at that or a later version."""
    path = card_path(root, claim.system, claim.configuration)
    if path is None:
        return [
            Finding(
                "G2",
                where,
                "CLAIM-REF",
                f"no card for {claim.system}/{claim.configuration}",
                ErrorKind.CONFIG,
                "/claim",
            )
        ]
    try:  # a card that does not load is a finding, not a crash
        card: object = load(path, registry)
    except IProofsError:
        card = None
    if not isinstance(card, ClaimCard):
        message = f"the card for {claim.system}/{claim.configuration} is no valid claim card"
        return [Finding("G2", where, "CLAIM-REF", message, ErrorKind.CONFIG, "/claim")]
    problems = []
    if card.configuration != claim.configuration:
        problems.append(f"card configuration is {card.configuration!r}")
    if claim.card_version > card.card_version:  # card versions only increase
        problems.append(
            f"card_version {claim.card_version} is newer than the card's {card.card_version}"
        )
    return [Finding("G2", where, "CLAIM-REF", p, ErrorKind.CONFIG, "/claim") for p in problems]


# ---------------------------------------------------------------- G4 derived recompute


def repo_root(start: Path) -> Path:
    """The repository root: the nearest ancestor that holds the schema tree."""
    for d in [start.resolve(), *start.resolve().parents]:
        if (d / "schema" / "quantity" / "1.schema.json").is_file():
            return d
    raise IProofsError(ErrorKind.CONFIG, f"{start} is not inside the repository")


def resolve(root: Path, pointer: str, run_dir: Path | None = None) -> object:
    """Value at `<repo-relative file>#<json pointer>`, or None when it does not exist. A
    pointer resolves only inside the repository or, given one, the checked run's directory
    (a run written outside the repository points into itself by absolute path)."""
    return _resolver(root, run_dir)(pointer)


def _resolver(root: Path, run_dir: Path | None) -> Callable[[str], object]:
    """Read each referenced document once while checking a record. Bound memory on large indexes."""
    root = root.resolve()
    allowed = (root, run_dir.resolve()) if run_dir is not None else (root,)

    @lru_cache(maxsize=32)
    def document(file: str) -> object:
        path = (root / file).resolve()
        if path.suffix not in {".json", ".yaml", ".yml"} or not any(
            path.is_relative_to(d) for d in allowed
        ):
            return None
        return parse_tree(path) if path.is_file() else None

    def lookup(pointer: str) -> object:
        file, _, frag = pointer.partition("#")
        node = document(file)
        for part in filter(None, frag.split("/")):
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(node, Mapping) and key in node:
                node = node[key]
            elif isinstance(node, list) and key.isdigit() and int(key) < len(node):
                node = node[int(key)]
            else:
                return None
        return copy.deepcopy(node)  # the cached tree stays as parsed

    return lookup


def _as_input(value: object) -> Mapping[str, object] | None:
    """A stored quantity, or a structural number (for example proofs/0/tokens_covered)."""
    if isinstance(value, Mapping) and "value" in value:
        return value
    if isinstance(value, int | float) and not isinstance(value, bool):
        return {"value": value, "source": {"kind": "harness", "ref": ""}}
    return None


def _gpus(root: Path, inputs: list[str], profile: str, lookup: Callable[[str], object]) -> int:
    """GPU count of the run's profile, from the reference file a stored run's price input points
    into (v0.1 and v1.0 runs priced themselves)."""
    for pointer in inputs:
        file = pointer.partition("#")[0]
        if "price_per_gpu_hour_usd" in pointer and (root / file).is_file():
            gpu = lookup(f"{file}#/profiles/{profile}/gpu")
            return int(gpu["count"]) if isinstance(gpu, Mapping) else 0
    return 0


def _substituted_row(
    root: Path, doc: Mapping[str, object], registry: SchemaRegistry | None
) -> bool:
    """Is the run a reference row with a declared precision substitution (PM-2, §4.5): as
    system.yaml declares it now, or as the run recorded it (a row stored before the declaration
    was withdrawn, such as the plain-serving runs, keeps its flags)?"""
    from iproofs.validate.precision import substituted  # noqa: PLC0415

    workload = doc.get("workload")
    if doc.get("system_kind") != "reference" or not isinstance(workload, Mapping):
        return False
    metrics = doc.get("metrics")
    recorded = isinstance(metrics, Mapping) and any(  # the row as the runner recorded it
        isinstance(q, Mapping) and (q.get("quality") or {}).get("precision_substituted")
        for q in metrics.values()
    )
    return recorded or substituted(
        root,
        str(doc.get("system")),
        str(workload.get("id")),
        registry or SchemaRegistry.from_tree(root / "schema"),
    )


def check_derived(path: Path, root: Path, registry: SchemaRegistry | None = None) -> list[Finding]:
    """G4: every derived quantity recomputes bit for bit from its stored inputs."""
    doc = parse_tree(path)
    metrics = doc.get("metrics")
    quantities = (
        (f"/metrics/{name}", q)
        for name, q in (sorted(metrics.items()) if isinstance(metrics, Mapping) else ())
        if isinstance(q, Mapping) and q.get("grade") == "derived"
    )
    return _check_quantities(path, root, quantities, run=doc, registry=registry)


def _check_quantities(
    path: Path,
    root: Path,
    quantities: Iterable[tuple[str, Mapping[str, object]]],
    *,
    run: Mapping[str, object] | None = None,
    registry: SchemaRegistry | None = None,
) -> list[Finding]:
    from iproofs.derive import UnknownFormula, recompute  # noqa: PLC0415 (layer 3)

    full = path.resolve()
    rel = full.relative_to(root).as_posix() if full.is_relative_to(root) else str(path)
    lookup = _resolver(root, full.parent if run is not None else None)
    reference = run is not None and run.get("system_kind") == "reference"
    substituted = run is not None and _substituted_row(root, run, registry)
    found: list[Finding] = []
    for where, q in quantities:
        source = q.get("source")
        raw = source.get("inputs", []) if isinstance(source, Mapping) else None
        if not isinstance(raw, list):
            found.append(
                Finding(
                    "G4", rel, "DER-3", "source.inputs is not a list", ErrorKind.INTEGRITY, where
                )
            )
            continue
        pointers = [str(p) for p in raw]
        inputs = [(p, _as_input(lookup(p))) for p in pointers]
        missing = [p for p, v in inputs if v is None]
        # A value derived from inputs that no longer resolve cannot be checked (DER-3). A null
        # stored with missing_input, or an all-failed statistic, is recomputed as it is.
        if missing and q.get("value") is not None:
            found.append(
                Finding(
                    "G4", rel, "DER-3", f"inputs missing: {missing}", ErrorKind.INTEGRITY, where
                )
            )
            continue
        try:
            gpus = (
                _gpus(root, pointers, str(run.get("profile", "")), lookup) if run is not None else 0
            )
            fresh = recompute(q, inputs, gpus, reference=reference)
        except UnknownFormula as e:
            found.append(
                Finding("G4", rel, "DER-2", f"unknown formula {e}", ErrorKind.INTEGRITY, where)
            )
            continue
        except (IProofsError, LookupError, TypeError, ValueError, ZeroDivisionError) as e:
            found.append(  # inputs of the wrong number or shape: no value to compare (DER-3)
                Finding(
                    "G4",
                    rel,
                    "DER-3",
                    f"inputs {pointers} do not recompute: {e}",
                    ErrorKind.INTEGRITY,
                    where,
                )
            )
            continue
        if substituted:  # PM-2 (§4.5) flags every quantity of the row, inputs or not
            fresh["quality"] = {**(fresh.get("quality") or {}), "precision_substituted": True}  # type: ignore[dict-item]
        # a record made before STANDARD.md carries `tier`, which no formula writes (§12)
        if fresh != {k: v for k, v in q.items() if k != "tier"}:
            formula = str(source.get("ref")) if isinstance(source, Mapping) else ""
            stored, computed = repr(q.get("value")), repr(fresh.get("value"))
            if run is not None:
                stored += f" ({q['null_reason']})"
                computed += f" ({fresh['null_reason']})"
            found.append(
                Finding(
                    "G4",
                    rel,
                    "DER-1",
                    f"{formula} inputs {pointers}: stored {stored} != recomputed {computed}",
                    ErrorKind.INTEGRITY,
                    where,
                )
            )
    return found


def check_controls_summary(path: Path, root: Path) -> list[Finding]:
    """INV-CTRL-5: `summary` and `disclosure_pending` equal what `controls` implies."""
    from iproofs.controls import disclosure_pending, summary  # noqa: PLC0415 (layer 5)

    full = path.resolve()
    rel = full.relative_to(root).as_posix() if full.is_relative_to(root) else str(path)
    doc = parse_tree(path)
    records = doc.get("controls")
    if not isinstance(records, list):
        return []
    found = []
    if doc.get("summary") != (want := summary(records)):
        found.append(
            Finding(
                "G4",
                rel,
                "INV-CTRL-5",
                f"summary {doc.get('summary')} != recomputed {want}",
                ErrorKind.INTEGRITY,
                "/summary",
            )
        )
    if doc.get("disclosure_pending") != (pending := disclosure_pending(records)):
        found.append(
            Finding(
                "G4",
                rel,
                "INV-CTRL-5",
                f"disclosure_pending must be {pending}",
                ErrorKind.INTEGRITY,
                "/disclosure_pending",
            )
        )
    return found


def _index_statistics(doc: Mapping[str, object]) -> list[tuple[str, Mapping[str, object]]]:
    """(pointer, quantity) of every aggregate statistic across repetitions (D-STAT) a release
    index stores, the figures G4 recomputes there (§12, §13). The v0.1 index's other formulas
    (overheads, provider spread) were computed when it was made, from files that have changed
    since; a published release is a fixed file (§12), so they are not recomputed."""
    out: list[tuple[str, Mapping[str, object]]] = []
    configurations = doc.get("configurations")
    for i, c in enumerate(configurations if isinstance(configurations, list) else []):
        stats = c.get("statistics") if isinstance(c, Mapping) else None
        for name, q in sorted(stats.items()) if isinstance(stats, Mapping) else []:
            source = q.get("source") if isinstance(q, Mapping) else None
            ref = source.get("ref") if isinstance(source, Mapping) else None
            if q.get("grade") == "derived" and str(ref).startswith("derive:D-STAT@"):
                out.append((f"/configurations/{i}/statistics/{name}", q))
    return out


def check_index_derived(path: Path, root: Path) -> list[Finding]:
    """G4 on releases/*/index.json: every aggregate statistic across repetitions recomputes bit
    for bit from the run values it points at (§13)."""
    return _check_quantities(path, root, _index_statistics(parse_tree(path)))
