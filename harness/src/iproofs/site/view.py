"""Every value the site prints, from the level file and a board file (STANDARD.md §12).

`site_view(root, board)` returns plain JSON-able data the site's data is written from, read from
the `board/2` file `board` (a release's, or a preview's). No number is typed or recomputed here
(AGENTS.md rule 3): every figure is a `quantity/1` value as the board file stores it, with the
JSON Pointer it was read from. Pure apart from the reads in `inputs`.
"""

from pathlib import Path
from typing import Any

from iproofs.derive import ADAPTER_PHASE_TOLERANCE
from iproofs.schema import SchemaRegistry
from iproofs.site import inputs, system
from iproofs.site.inputs import REPOSITORY

# §6.1: the six checks, in the table's order (the entry gate; the glyph is the petals below)
CHECKS = ("run", "model", "prompt", "reply", "no_weight_file", "fidelity")
STATES = ("held", "failed", "undecided")
LINK_REF = "main"
# §8: the five criteria, in the glyph's order (top to bottom)
PETALS = ("unforgeable", "weights_hidden", "faithful_model", "machine_checked", "no_trusted_party")
# §8.1: a petal's decided step, a word (None: not decided), and the ink each step is drawn in
STEPS = ("green", "amber_upper", "amber_lower", "red", None)
STEP_STATE = {"green": "green", "amber_upper": "amber", "amber_lower": "amber", "red": "red",
              None: "hollow"}  # fmt: skip
RED_CAUSES = ("not_stated", "stated", "check_failed")
HOLLOW_CAUSES = ("not_read", "not_decided", "proof_build_not_run")
BASES = ("statement", "test")
# Formally verified's scope card (§8.5): printed as recorded facts, it sets no state
SCOPE_ROWS = ("soundness", "zero_knowledge", "completeness")
SCOPE_COLS = ("protocol", "verifier_run", "prover_run")
SCOPE_VALUES = ("machine_checked", "paper", "tested", "not_stated", "does_not_apply")


def _escape(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def figure(q: Any, pointer: str, board: str) -> dict[str, Any] | None:
    """A stored quantity as the pages print it, labels unchanged, with where it was read; None
    where the board holds none."""
    if not isinstance(q, dict):
        return None
    stats = q.get("stats") or None
    return {
        "value": q["value"],
        "unit": q["unit"],
        "scope": q["scope"],
        "grade": q["grade"],
        "null_reason": q["null_reason"],
        "n": stats["n"] if stats else None,
        "stats": stats,
        "formula": q["source"]["ref"],
        "source": f"{board}#{pointer}",
        # the board's own words on how it was taken or why it is none
        "note": q.get("note"),
    }


def _system(sid: str, facts: Any, root: Path) -> dict[str, Any]:
    row = facts.rows.get(sid)
    # the publisher's repository, as the claim card pins it (`upstream.repo`)
    card = root / "systems" / sid / "claim.yaml"
    doc = inputs.read_yaml(card) if card.is_file() else {}
    up = doc.get("upstream")
    sources = doc.get("sources") or {}
    return {
        "id": sid,
        "name": row.name if row is not None else sid,
        "licence": None if row is None or row.licence is None else
        {"name": row.licence.name, "url": row.licence.url},
        "repo": str(up["repo"]) if isinstance(up, dict) and up.get("repo") else None,
        # the claim card's links by field (`sources`), for the Stated security line's link
        "sources": {str(k): str(v) for k, v in sources.items()},
        # a row that runs a change to the publisher's code, written by this project's owner (§12)
        "pin": None if row is None or row.pin is None else
        {"pull": row.pin.pull, "url": row.pin.url, "merged": row.pin.merged,
         "by_owner": row.pin.by_owner, "upstream_commit": row.pin.upstream_commit,
         "upstream_outcome": row.pin.upstream_outcome, "record": row.pin.record},
        # the publisher's paper at the row's pinned commit, linked from the band; a link at
        # another commit stops the build
        "paper": _paper(sid, row.paper if row is not None else None, up),
        # who publishes it, on its card under its name: an organisation's name and mark, or one
        # person's GitHub account (web/DEPTH.md); a mark the site does not serve stops the build
        "publisher": _publisher(sid, row.publisher if row is not None else None, root),
        # how a generation phase of its own generates, in the publisher's words (§4.3)
        "generation": None if row is None or row.generation is None else
        {"words": row.generation.words, "quote": row.generation.quote,
         "url": row.generation.url},
    }  # fmt: skip


def _publisher(sid: str, pub: Any, root: Path) -> dict[str, Any] | None:
    """Who publishes a system, as its card prints them. An organisation's mark is a file the site
    serves (web/app/public/); a person is named by their GitHub account."""
    if pub is None:
        return None
    if pub.mark is not None and not (root / "web" / "app" / "public" / pub.mark).is_file():
        raise inputs.config(f"{sid}: the publisher's mark {pub.mark} is not under web/app/public/")
    return {"name": pub.name, "kind": pub.kind, "handle": pub.handle, "mark": pub.mark}


def _paper(sid: str, url: str | None, up: object) -> str | None:
    """The publisher's paper, a file of its repository at the commit the claim card pins: a link
    at any other commit would show another version of it than the one the row runs."""
    if url is None:
        return None
    commit = up.get("commit") if isinstance(up, dict) else None
    if not commit or f"/blob/{commit}/" not in url:
        raise inputs.config(f"{sid}: the paper {url} is not at the pinned commit {commit}")
    return url


def _quotes(raw: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    return [{"text": q["text"], "url": q["url"]} for q in raw or []]


def _form(step: str | None, state: str, cause: str | None) -> str:
    """How an arm is drawn beside its ink: `cut` for amber in lesser part, `open` for a red the
    publisher's silence set (§8.1); "" otherwise."""
    if step == "amber_lower":
        return "cut"
    if state == "red" and cause == "not_stated":
        return "open"
    return ""


def _formal(pid: str, raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if raw is None:
        return None
    card = raw["scope_card"]
    for r in SCOPE_ROWS:
        for c in SCOPE_COLS:
            if card[r][c]["value"] not in SCOPE_VALUES:
                raise inputs.config(f"petal {pid}: scope card {r}/{c} {card[r][c]['value']!r}")
    build = raw.get("build")
    if build is not None and build["status"] not in ("built", "failed", "stopped"):
        raise inputs.config(f"petal {pid}: proof build status {build['status']!r}")
    return {
        "build": build,
        "stated_step": raw["stated_step"],
        "reach": raw["reach"],
        "tool": raw["tool"],
        "theorem": raw["theorem"],
        "theorem_url": raw["theorem_url"],
        "trusted_base": list(raw["trusted_base"]),
        "input_code_unverified": raw["input_code_unverified"],
        "scope_card": {r: {c: {"value": card[r][c]["value"],
                               "quotes": _quotes(card[r][c]["quotes"])}
                           for c in SCOPE_COLS} for r in SCOPE_ROWS},
        # the highest step the stated reach allows, and the scope card's bounds (§8.5)
        "ceiling": raw["ceiling"],
        "scope_bounds": {r: None if not raw["scope_bounds"].get(r) else
                         {"text": raw["scope_bounds"][r]["text"],
                          "quotes": _quotes(raw["scope_bounds"][r]["quotes"])}
                         for r in SCOPE_ROWS},
        "conclusion": raw["conclusion"],
        "limits": [{"plain": str(i["plain"]), "quotes": _quotes(i["quotes"])}
                   for i in raw["limits"]],
        # each fact's own quotes, printed with it
        "said": {k: {"quotes": _quotes(v.get("quotes")),
                     **({"plain": str(v["plain"])} if v.get("plain") else {})}
                 for k, v in raw["said"].items()},
    }  # fmt: skip


def _glyph(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """§8.1: the five petals as the board stores them, in the glyph's order, each with its step,
    its cause and the form its arm is drawn in. No count, total or order over petals."""
    if [p["id"] for p in raw] != list(PETALS):
        raise inputs.config(f"glyph petals {[p['id'] for p in raw]}, the site draws {PETALS}")
    out = []
    for p in raw:
        pid, step, state, cause = p["id"], p["step"], p["state"], p["cause"]
        if step not in STEPS or state != STEP_STATE[step]:
            raise inputs.config(f"petal {pid}: step {step!r}, state {state!r}")
        allowed = {"red": RED_CAUSES, "hollow": HOLLOW_CAUSES}.get(state, (None,))
        if cause not in allowed:
            raise inputs.config(f"petal {pid}: {state} with cause {cause!r}")
        if p["basis"] not in BASES:
            raise inputs.config(f"petal {pid}: basis {p['basis']!r}")
        # a fact the decision read carries a note: the reader's reading, not the publisher's words
        reading = p.get("reading", False)
        if not isinstance(reading, bool):
            raise inputs.config(f"petal {pid}: reading {reading!r}")
        visible = p.get("visible")
        out.append({"id": pid, "state": state, "step": step, "cause": cause,
                    "basis": p["basis"], "reading": reading, "reason": p["reason"],
                    "notes": [str(n) for n in p.get("notes") or []],  # our reading (§4.4)
                    "quotes": _quotes(p.get("quotes")),
                    "sources": [{"path": d["path"], "url": d["url"]}
                                for d in p.get("sources_read") or []],
                    "lowered_by": list(p["lowered_by"]), "form": _form(step, state, cause),
                    "next": p["next"],
                    "formal": _formal(pid, p.get("formal")),
                    "visible": None if visible is None else
                    [{"item": v["item"], "tag": v["tag"], "quotes": _quotes(v["quotes"])}
                     for v in visible],
                    "visible_at_least": p.get("visible_at_least", False) is True,
                    "forms": [{"item": f["item"], "quotes": _quotes(f["quotes"])}
                              for f in p.get("forms") or []],
                    # what the petal lacks for Met, what its step comes from, the facts its
                    # reading rests on, the Why line's inputs and the facts the page words it from
                    "to_met": list(p["to_met"]),
                    "came_from": p["sources"],
                    "read_facts": [dict(f) for f in p.get("read_facts") or []],
                    "why": p.get("why"),
                    "facts": next((p[k] for k in ("bound", "hiding", "fidelity", "trust")
                                   if k in p), None)})  # fmt: skip
    return out


def _checks(raw: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for cid in CHECKS:
        c = raw[cid]
        if c["state"] not in STATES:
            raise inputs.config(f"check {cid}: unknown state {c['state']!r}")
        out.append({"id": cid, "state": c["state"], "cause": c["cause"],
                    "note": c.get("note"), "evidence": list(c["evidence"]),
                    "trials": [dict(t) for t in c.get("trials", [])]})  # fmt: skip
    return out


# §4.2 (the further reply #1 to #3 in held GPU-seconds, the multiples #4 and #5, the one-time
# work and its mark #7 and #8, the proved rate #10, verify time #13 and proof size #14): the row's
# figures by their board keys
ROW_FIGURES = ("held_seconds_per_reply", "generation_seconds_per_reply",
               "proving_seconds_per_reply", "total_multiple", "proving_multiple",
               "one_time_seconds", "one_time_mark_replies",
               "proved_tokens_per_second", "verify_seconds_per_reply",
               "proof_bytes_per_reply")  # fmt: skip
# §4.2 #12: device use during prove, each a figure but the CPU model, which is a name
DEVICE_FIGURES = ("gpu_util_mean", "gpu_memory_peak", "cpu_seconds_per_reply", "cpus_busy_mean",
                  "host_memory_peak")  # fmt: skip


def _device(raw: dict[str, Any], at: str, board: str) -> dict[str, Any]:
    return {**{k: figure(raw.get(k), f"{at}/{k}", board) for k in DEVICE_FIGURES},
            "cpu_model": raw.get("cpu_model")}  # fmt: skip


def _split(raw: dict[str, Any]) -> dict[str, Any]:
    """Where the generation part, or the fixed work of the prover's start, comes from (§4.3): the
    marks, or the adapter's phases with each session's check against the prove call and the
    share it is checked within."""
    return {**raw, "tolerance": ADAPTER_PHASE_TOLERANCE if raw["source"] == "adapter" else None}


def _ended_early(raw: Any, at: str, board: str) -> dict[str, Any]:
    """§3.1, §4.8: the row's replies that ended at a declared end token and the reply tokens
    proved, as the pages print them; nothing for a row whose system declares no end tokens."""
    if not isinstance(raw, dict):
        return {}
    return {"ended_early": {"end_tokens": list(raw["end_tokens"]),
                            **{k: figure(raw[k], f"{at}/{k}", board)
                               for k in ("replies", "tokens_proved")}}}  # fmt: skip


def _row(raw: dict[str, Any], at: str, board: str, rung: dict[str, Any]) -> dict[str, Any]:
    return {
        "system": raw["system"],
        # §9: the system of the prover's current version, on the row of an earlier one
        "earlier_version_of": raw.get("earlier_version_of"),
        "rung": rung["id"],
        "workload": raw["workload"],
        "configuration": raw["configuration"],
        "commit": raw["commit"],
        "identity": raw["identity"],
        # the profile the row ran on (§4.6)
        "profile": raw["profile"],
        "checks": _checks(raw["checks"]),
        "glyph": _glyph(raw["glyph"]),
        "passed": raw["passed"],
        "position": raw["position"],
        # §4.1: each required figure the row lacks, with why; a row with any has no position
        "incomplete": [dict(g) for g in raw["incomplete"]],
        "figures": {k: figure(raw.get(k), f"{at}/{k}", board) for k in ROW_FIGURES},
        "device": _device(raw["device"], f"{at}/device", board),
        "sessions": [dict(s) for s in raw["sessions"]],
        # §5.1: sessions that count in no figure, with their reason; sessions at another identity
        "incomplete_sessions": [dict(s) for s in raw["incomplete_sessions"]],
        "archived_sessions": [dict(s) for s in raw["archived_sessions"]],
        # §7.3: the row's two tests against the bar, on its replies' top-token agreement
        "fidelity": raw["fidelity"],
        "top_token": raw["top_token"],
        # §4.8, §7.5: KL, a detail printed only where measured
        "kl": raw["details"]["kl"],
        # §4.8, §7.2: matched leading tokens, a detail
        "matched_leading_tokens": raw["details"]["matched_leading_tokens"],
        # §3.1, §4.8: replies that ended early, only for a system that declares end tokens
        **_ended_early(raw["details"].get("ended_early"), f"{at}/details/ended_early", board),
        "security": raw["security"],
        "proved_precision": raw["proved_precision"],
        "proving_batch": raw["proving_batch"],
        # §4.2 #14: the verifier inputs given once per model or commitment, outside proof size
        "verifier_inputs": [dict(v) for v in raw["verifier_inputs"]],
        # §11.4: each figure a record made before STANDARD.md captured by an older method, with
        # the note naming the difference, printed one step below the figure
        "capture": [dict(n) for n in raw["capture"]],
        "split": _split(raw["split"]),
        # §4.3: the fixed work of the prover's start moved from c to F, with each session's check
        # and the share it is checked within
        "fixed": _split(raw["fixed"]),
        "one_time_setups": [dict(s) for s in raw["one_time_setups"]],
        # completeness, the one property tested here: the replies of the counted sessions the
        # verify of §6.4 accepted (§5.1), over the replies asked
        "honest_accepted": raw["replies"]["accepted"],
        # §5.1: the replies asked and accepted, per session, and each proof not accepted with the
        # verifier's exit code and last line
        "replies": raw["replies"],
        # where the row's plain numbers (session values, mean prefix) are read from
        "record": f"{board}#{at}",
    }


def _baseline(raw: dict[str, Any], at: str, board: str) -> dict[str, Any]:
    return {
        "serving": raw["serving"],
        "run_id": raw["run_id"],
        "profile": raw["profile"],
        "gpus": raw["gpus"],
        "concurrency": raw["concurrency"],
        "cause": raw["cause"],
        "seconds_per_reply": figure(raw["seconds_per_reply"], f"{at}/seconds_per_reply", board),
        # §4.2 #11: the reply tokens per held second it serves, with the board's note on what it
        # counts (one run, the timed replies, the GPUs)
        "served_tokens_per_second": figure(raw["served_tokens_per_second"],
                                           f"{at}/served_tokens_per_second", board),
        "gpu_model": raw["gpu_model"],
        # §4.5: the rate at each concurrency of the ladder, the full-load rung among them
        "ladder": [{"concurrency": c["concurrency"],
                    "rate": figure(c["replies_per_gpu_second"],
                                   f"{at}/ladder/{i}/replies_per_gpu_second", board)}
                   for i, c in enumerate(raw["ladder"])],
    }  # fmt: skip


def _fidelity(raw: dict[str, Any], at: str, board: str) -> dict[str, Any]:
    return {
        "record": f"{board}#{at}",
        "bar": raw["bar"],
        "cause": raw["cause"],
        # §7.1: each part of the fidelity run, its record, engine and batching
        "runs": [dict(r) for r in raw["runs"]],
        # §4.8: each control's matched leading tokens and KL over the rung's KL windows
        "controls": [{"id": c["id"], "kind": c["kind"], "status": c["status"],
                      "mean_prefix": c["mean_prefix"],
                      "kl": figure(c["kl"], f"{at}/controls/{i}/kl", board)}
                     for i, c in enumerate(raw["controls"])],
    }  # fmt: skip


def _rung(
    level_rung: dict[str, Any], raw: dict[str, Any] | None, at: str, board: str
) -> dict[str, Any]:
    """One rung: its head from the level file, its baseline, fidelity and rows from the board
    (none while it has not been run)."""
    rung = {
        "id": level_rung["id"],
        "model": level_rung["model"],
        "publisher": level_rung["publisher"],
        "parameters_total": level_rung["parameters_total"],
        "parameters_active": level_rung.get("parameters_active"),
        "requests_per_session": level_rung["requests_per_session"],
        # §7.1: the precision of the rung's fidelity reference
        "reference_dtype": level_rung["reference"]["dtype"],
        "systems_run": 0,
        "baseline": None,
        "fidelity": None,
        "top_token": None,
        "rows": [],
    }
    if raw is None:
        return rung
    for key in (
        "model",
        "publisher",
        "parameters_total",
        "parameters_active",
        "requests_per_session",
    ):
        rung[key] = raw[key]
    rung["systems_run"] = raw["systems_run"]
    rung["baseline"] = _baseline(raw["baseline"], f"{at}/baseline", board)
    rung["fidelity"] = _fidelity(raw["fidelity"], f"{at}/fidelity", board)
    # §7.4: the top-token figures of the rung's rows and controls, printed beside fidelity; they
    # set no state. `record`: where the board holds them (a printed percentage names its value
    # there)
    tt = raw.get("top_token")
    rung["top_token"] = None if tt is None else {**tt, "record": f"{board}#{at}/top_token"}
    rung["rows"] = [_row(r, f"{at}/rows/{i}", board, rung) for i, r in enumerate(raw["rows"])]
    return rung


def _pages(rungs: list[dict[str, Any]]) -> None:
    """Each row's page: `/<system>`, or `/<system>-<rung>` for a system on more than one rung."""
    count: dict[str, int] = {}
    for rung in rungs:
        for row in rung["rows"]:
            count[row["system"]] = count.get(row["system"], 0) + 1
    for rung in rungs:
        for row in rung["rows"]:
            sid = row["system"]
            row["page"] = sid if count[sid] == 1 else f"{sid}-{rung['id']}"


def _versions(rungs: list[dict[str, Any]], systems: dict[str, dict[str, Any]]) -> None:
    """Each row's other versions on its rung, as links (§9): `newer`, the current version, on an
    earlier one's row; `older`, the earlier ones in the board's order, on the current one's."""
    for rung in rungs:
        rows = {row["system"]: row for row in rung["rows"]}

        def link(sid: str) -> dict[str, str]:
            return {"id": sid, "name": str(systems[sid]["name"]),
                    "page": str(rows[sid]["page"])}  # noqa: B023  # fmt: skip

        for sid, row in rows.items():
            head = row["earlier_version_of"]
            row["newer"] = link(head) if head in rows else None
            row["older"] = [link(s) for s, r in rows.items() if r["earlier_version_of"] == sid]


def not_run(facts: Any, ran: set[str]) -> list[dict[str, Any]]:
    """§1.4, §12: every system of the facts file with a reason and no row on the board, A to Z,
    each with the source of its reason."""
    out = []
    for sid, row in facts.rows.items():
        if row.reason is None or sid in ran:
            continue
        if row.reason not in inputs.REASONS:
            raise inputs.config(f"{inputs.FACTS} {sid}: unknown reason {row.reason!r}")
        src = row.reason_source
        if src is None and row.reason != "not yet run":  # the one reason with no source (§1.4)
            raise inputs.config(f"{inputs.FACTS} {sid}: a reason with no reason_source (§1.4)")
        source = None if src is None else {"words": src.words, "url": src.url}
        out.append({"id": sid, "name": row.name, "reason": row.reason, "source": source})
    return sorted(out, key=lambda r: str(r["name"]).lower())


def credit(facts: Any) -> dict[str, Any]:
    """Who builds the site and its members, in the facts file's order (a member is listed once
    its entry is there)."""
    c = facts.credit
    return {
        "builder": {"name": c.builder.name, "url": c.builder.url},
        "lead": {"name": c.lead.name, "url": c.lead.url},
        "members": [{"name": m.name, "url": m.url, "mark": m.mark} for m in c.members],
    }


def site_view(root: Path, board: Path) -> dict[str, Any]:
    """The whole site's data (module docstring), from the board file `board`."""
    registry = SchemaRegistry.from_tree(root / "schema")
    facts = inputs.load_facts(root, registry)
    level, level_digest = inputs.level(root, registry)
    doc = inputs.board(board, registry)
    # the board's own pointer prefix: a path in the tree, or the file's name for a preview
    try:
        shown = board.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        shown = board.name
    raw = {r["id"]: (i, r) for i, r in enumerate(doc["rungs"])}
    if unknown := set(raw) - {r["id"] for r in level["rungs"]}:
        raise inputs.config(f"{shown}: rungs {sorted(unknown)} are not in {inputs.LEVEL}")
    rungs = []
    for lr in level["rungs"]:
        i, found = raw.get(lr["id"], (None, None))
        rungs.append(_rung(lr, found, f"/rungs/{i}", shown))
        rungs[-1]["original"] = inputs.original(root, lr)  # §7.1: where the reference came from
    _pages(rungs)
    ran = {row["system"] for r in rungs for row in r["rows"]}
    systems = {sid: _system(sid, facts, root) for sid in sorted(ran)}
    _versions(rungs, systems)
    request = doc["request"]
    # what each row's page prints from the records beside the board (§12)
    models = {k: {"precision_words": dict(v.precision_words or {})}
              for k, v in facts.models.items()}  # fmt: skip
    release_id = str(doc["release"])
    for rung in rungs:
        if rung["baseline"] is not None:
            rung["baseline"]["release"] = system.serving_release(root, rung["baseline"]["serving"])
            # the GPU the serving run's manifest records, by the facts file's short name
            model = rung["baseline"]["gpu_model"]
            rung["baseline"]["gpu"] = None if model is None else dict(facts.gpus).get(model, model)
        for row in rung["rows"]:
            row["statement"] = system.statement(root, release_id, row, request)
            row["machine"] = system.machine(root, release_id, row, dict(facts.gpus))
            row["precision"] = system.precision(root, row, models)
            row["trials_kept"] = system.kept_trials(root, release_id, row)
    engine = inputs.engine(root)
    return {
        "repository": REPOSITORY,
        "link_ref": LINK_REF,
        "licence": facts.site.licence,
        "credit": credit(facts),
        "level": {
            "id": level["id"],
            "name": level["name"],
            "path": inputs.LEVEL,
            "digest": level_digest,
        },
        "release": {
            "id": doc["release"],
            "date": doc["date"],
            "board": shown,
            # the commit of STANDARD.md the board follows, and the level file it read (§3.1, §12)
            "standard": doc["standard"],
            "level_digest": doc["level"]["digest"],
        },
        "request": {
            "prompt_tokens": request["prompt_tokens"],
            "output_tokens": request["output_tokens"],
            "decoding": request["decoding"],
        },
        "engine": None
        if engine is None
        else {"name": engine.get("name"), "version": engine.get("version")},
        "checks": list(CHECKS),
        "petals": list(PETALS),
        "order_margin": level["order"]["margin"],
        # the level's constants the checks page words its rules with
        "constants": {
            "slots": level["sessions"]["slots"],
            "attempts_per_slot": level["sessions"]["attempts_per_slot"],
            "plateau": level["baseline"]["plateau"],
            "ladder_top": max(level["baseline"]["ladder"]),
            "timed_batches": level["baseline"]["timed_batches"],
            # §4.2 #8: the share of the total the one-time work stops mattering at
            "one_time_share": level["one_time_share"],
            # §7.3: where a test's p reaches its floor (2^-n exact, 1 / (1 + resamples) drawn)
            "fidelity_exact_up_to": level["fidelity"]["exact_up_to"],
            "fidelity_resamples": level["fidelity"]["resamples"],
            # §7.1: the llama.cpp pin that makes the quantized copies, in a copy's title
            "fidelity_engine": dict(level["fidelity"].get("engine") or {}),
        },
        # what the prompts are cut from (§3.2), for the Fidelity section's limits
        "corpus": inputs.corpus(root),
        "rungs": rungs,
        "systems": systems,
        "not_run": not_run(facts, ran),
        # the systems the level file names on a rung, run or not (their addresses redirect home
        # while they have no page)
        "planned": sorted({sid for r in level["rungs"] for sid in r.get("workloads") or {}}),
        # the Learn pages' words (web/content/) with About's, None in a tree with none
        "learn": _learn(root, facts, level),
    }


def _learn(root: Path, facts: Any, level: dict[str, Any]) -> dict[str, Any] | None:
    """The Learn pages' words, and About's beside them with its slots filled from the records:
    the facts file's names as links and the level file's name and path."""
    learn = inputs.learn(root)
    if learn is None:
        return None
    c = facts.credit
    slots = {
        "lead": f"[{c.lead.name}]({c.lead.url})",
        "builder": f"[{c.builder.name}]({c.builder.url})",
        "level": str(level["name"]),
        "level_path": inputs.LEVEL,
    }
    return {**learn, "about": inputs.about(root, slots)}
