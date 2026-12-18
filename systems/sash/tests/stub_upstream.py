#!/usr/bin/env python3
"""A stand-in for every upstream process the SASH adapter starts, for CPU tests only.

The adapter runs `stub_upstream.py <argv...>` when IPROOFS_SASH_EXEC names this file. It writes
the few files the adapter reads next, shaped as upstream's source says they are; nothing here
is a captured upstream output. IPROOFS_SASH_STUB_GRID picks the `boundary-grid` outcome
(`accept`, `reject_segment`, `reject_chain`, `panic`), IPROOFS_SASH_STUB_TOK the ids every
layer-0 statement states, IPROOFS_SASH_STUB_CAP the compute capability `nvidia-smi` reports
(`cuobjdump` always lists sm_90 code).
"""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

# prover/src/compose.rs EDGES at eb95bfa, the names `provenance.binding` prints
EDGES = (
    "residual stream into the first norm's reduction",
    "first norm's output into the q, k, v matmul inputs",
    "q, k, v outputs into the attention block",
    "attention scores and values into the attention output",
    "attention output into the o matmul input",
    "o output into the first residual add",
    "first residual add into the second norm's reduction",
    "second norm's output into the gate and up matmul inputs",
    "gate and up outputs into the SwiGLU product",
    "SwiGLU output into the down matmul input",
    "down output into the second residual add",
    "each matmul's input times the pinned weights into its accumulator",
    "residual stream out of this segment into the next layer's segment",
    "keys and values out of this token block into the next block",
    "embedding row into the first segment's residual stream",
    "logits into the emitted token",
)
UNBINDS = {"residual-stream": {1, 2, 3, 5, 6, 7, 8, 9, 10, 11}, "layer-boundary": {13},
           "kv-boundary": {14}, "argmax": {16}, "embedding": {15}, "argmax-lax": {16}}  # fmt: skip


def host(p: str) -> Path:
    return Path(os.environ["IPROOFS_IO"] + p[3:]) if p.startswith("/io") else Path(p)


def opt(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def bound(ser: Path, tag: str) -> bool:
    """The stand-in's proof of a segment is the sha256 of its statement, so a changed statement
    is a rejected segment, as verify_composed's Horner checks make it."""
    fixed = (ser / f"{tag}.fixed.json").read_bytes()
    return (ser / f"{tag}.proof.json").read_text() == hashlib.sha256(fixed).hexdigest()


def grid_of(argv: list[str]) -> int:
    """boundary-grid on the stand-in's files: every proof bound to its statement, and each id of
    the last block equal to the argmax the head before it emitted."""
    ser = host(opt(argv, "--dir"))
    plan = host(opt(argv, "--plan")).read_text().splitlines()
    tags = [ln.split()[-1] for ln in plan if ln and not ln.startswith("#")]
    accepted = sum(bound(ser, t) for t in tags)
    blocks = sorted({int(re.match(r"B(\d+)", t).group(1)) for t in tags})  # type: ignore[union-attr]
    b = blocks[-1]
    load = lambda t: json.loads((ser / f"{t}.fixed.json").read_text())  # noqa: E731
    tok_in, here, before = (
        load(f"B{b}L0")["tok_in"],
        load(f"B{b}head")["tok_out"],
        load(f"B{b - 1}head")["tok_out"],
    )
    emitted = [before[-1], *here[:-1]]
    bad = [t for t, (i, e) in enumerate(zip(tok_in, emitted, strict=True)) if i != e]
    ok = accepted == len(tags) and not bad
    doc = {"result": {"all_chain": True, "failures": [],
                      "verified": {"run": len(tags), "accepted": accepted,
                                   "all": accepted == len(tags)},
                      "tokens": {"all": not bad, "mismatches": bad, "unbacked": []}}}  # fmt: skip
    print(json.dumps(doc, indent=1))
    print(f"grid: {'ok' if ok else 'FAIL'}", file=sys.stderr)
    return 0 if ok else 1


def grid(outcome: str) -> int:
    if outcome == "panic":
        print("thread 'main' panicked at prover/src/boundary.rs: stub", file=sys.stderr)
        return 101
    bad = outcome == "reject_segment"
    chain = outcome != "reject_chain"
    doc = {"result": {"all_chain": chain, "failures": [] if chain else ["B1L0 -> B1L1"],
                      "verified": {"run": 8, "accepted": 7 if bad else 8, "all": not bad},
                      "tokens": {"all": True, "mismatches": [], "unbacked": []}}}  # fmt: skip
    print(json.dumps(doc, indent=1))
    print(f"grid: {'FAIL' if bad or not chain else 'ok'}", file=sys.stderr)
    return 1 if bad or not chain else 0


def harness(argv: list[str]) -> int:
    mod = argv[argv.index("-m") + 1] if "-m" in argv else ""
    if mod == "harness.witness.gen_ids":  # which proofs were released before this request began
        seen = (
            sorted(p.name for p in host("/io/proofs").iterdir())
            if host("/io/proofs").is_dir()
            else []
        )
        with host("/io/stub-released.jsonl").open("a") as f:
            f.write(json.dumps(seen) + "\n")
    elif mod == "harness.witness.extract":  # common.tokens() and ppl.ACALIB write these
        for name in ("tokens.npz", "attn_ranges.json"):
            (host(os.environ["ZK_OUT"]) / name).touch()
    elif mod == "harness.witness.shapes" and "--merge" in argv:
        ao = int(os.environ.get("IPROOFS_SASH_STUB_AO", "20"))
        worst = {"kmax": 19, "ao_rem_bits": ao, "fold_rem_bits": 15, "fold_alpha": 6}
        host(opt(argv, "--out")).write_text(json.dumps({"worst": worst}))
    elif mod == "harness.witness.plan":
        nb, hb = int(opt(argv, "--blocks")), opt(argv, "--head-blocks").split(",")
        last = int(opt(argv, "--layers").split("-")[1])
        wit = opt(argv, "--dir")  # each sequence's own witness directory, as plan.py writes it
        lines = [f"--table-bits 24 --witness {wit}/witness_B{b}_L{k} --ser-tag B{b}L{k}"
                 for b in range(nb) for k in range(last + 1)]  # fmt: skip
        hf = next(a.removeprefix("--head-flags=") for a in argv if a.startswith("--head-flags="))
        # plan.py L209: a head line's own per-row target
        lines += [f"--table-bits 25 --deq-per-row 501 --witness {wit}/head_B{b} {hf} "
                  f"--ser-tag B{b}head" for b in hb]  # fmt: skip
        host(opt(argv, "--out")).write_text("# stub plan\n" + "\n".join(lines) + "\n")
        host(opt(argv, "--emit-out")).write_text(lines[0] + "\n")
    elif "-c" in argv and "worst_of" in argv[argv.index("-c") + 1]:
        print(f"--ao-rem-bits {os.environ.get('IPROOFS_SASH_STUB_HEAD_AO', '20')}")
    return 0


def compose_chunks(argv: list[str]) -> int:
    lo, hi = map(int, opt(argv, "--plan-slice").split(":"))
    plan = host(opt(argv, "--plan")).read_text().splitlines()
    tags = [ln.split()[-1] for ln in plan if ln and not ln.startswith("#")][lo:hi]
    ser, tok = host(opt(argv, "--ser-dir")), json.loads(os.environ["IPROOFS_SASH_STUB_TOK"])
    nb = 1 + max(int(ln.split()[-1][1:].split("L")[0].split("h")[0]) for ln in plan
                 if ln and not ln.startswith("#"))  # fmt: skip
    for t in tags:
        fixed: dict[str, list[int]] = {"tok_in": tok if re.fullmatch(r"B\d+L0", t) else []}
        if t == f"B{nb - 1}head":  # the head emits each next id; the last is past the reply
            fixed = {"tok_out": [*tok[1:], 0]}
        elif t.endswith("head"):  # the last prompt block's head emits the reply's first id
            fixed = {"tok_out": [0] * (len(tok) - 1) + [tok[0]]}
        text = json.dumps(fixed, indent=1)
        (ser / f"{t}.fixed.json").write_text(text)
        (ser / f"{t}.claims.json").write_text("{}")
        (ser / f"{t}.proof.json").write_text(hashlib.sha256(text.encode()).hexdigest())
    # util.rs unsound_skips(), and the edges each switch unbinds (prover/README.md#L86-L102)
    skips = [a.removeprefix("--unsound-skip-") for a in argv if a.startswith("--unsound-skip-")]
    skips += ["argmax-lax"] * argv.count("--unsound-argmax-lax")
    off = {n for s in skips for n in UNBINDS[s]}
    edges = [{"n": n, "edge": e, "state": "unbound" if n in off else "bound"}
             for n, e in enumerate(EDGES, 1)]  # fmt: skip
    # chunks.rs L744-L746: one row per segment with its tag and the prove thread's seconds, here
    # 1 µs for a row of block 0 and 2 µs for one of block 1, so the sums stay below the call's own
    # wall time. IPROOFS_SASH_STUB_ROWS=none prints no rows, =drop leaves the slice's last out.
    block = lambda t: int(t[1:].split("L")[0].split("h")[0])  # noqa: E731
    rows = [{"ser_tag": t, "chunk_secs": 1e-6 * (1 + block(t))} for t in tags]
    rows = {"none": [], "drop": rows[:-1]}.get(os.environ.get("IPROOFS_SASH_STUB_ROWS", ""), rows)
    print(json.dumps({"provenance": {"unsound_skips": skips, "binding": {"edges": edges}},
                      "result": {"chunks": rows}}))  # fmt: skip
    return 0


def emit(argv: list[str]) -> int:
    """`cudaemit` and `genemit` into the store `--out` names, as cudagen.rs keeps it: a shape
    list carried forward and extended by the shapes not in it yet, rewritten byte for byte when
    nothing is new, and a manifest that also names the last run's source and its new count. A
    shape here is a digest of the arguments with the witness path left out, so a line emitted
    again for another sequence adds nothing; IPROOFS_SASH_STUB_NEW names one more shape every
    emission asks for. A dump whose directory is gone is refused, as the prover refuses it.
    IPROOFS_SASH_STUB_EMIT_REFUSE lists, comma-separated, `cudaemit` or `genemit` (every run of
    it refused), `<flag>=<min>` (both refused where the pin they read is at least `min`) or
    `<flag>@<text>` (both refused where the flag is passed and `text` is in the dump's path)."""
    if "--witness" in argv and not host(opt(argv, "--witness")).parent.is_dir():
        print(f"error: no dump at {opt(argv, '--witness')} (stub)", file=sys.stderr)
        return 1
    for rule in filter(None, os.environ.get("IPROOFS_SASH_STUB_EMIT_REFUSE", "").split(",")):
        flag, _, least = rule.partition("=")
        named, _, where = rule.partition("@")
        at = [i for i, a in enumerate(argv[:-1]) if a == flag]
        dump = opt(argv, "--witness") if "--witness" in argv else ""
        if (rule == argv[1] or (least and at and int(argv[at[-1] + 1]) >= int(least))
                or (where and named in argv and where in dump)):  # fmt: skip
            # a Rust panic's three lines: where, the message, the backtrace hint
            print("thread 'main' panicked at prover/src/cli.rs:1297:5:", file=sys.stderr)
            print(f"{rule}: the lowering is refused (stub)", file=sys.stderr)
            hint = "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace"
            print(hint, file=sys.stderr)
            return 1
    out, gen = host(opt(argv, "--out")), argv[1] == "genemit"
    out.mkdir(parents=True, exist_ok=True)
    store, manifest = (("gen_shapes.json", "gen_manifest.json") if gen
                       else ("shapes.json", "manifest.json"))  # fmt: skip
    # (family, first-seen name, Ir), as cudagen.rs writes the two lists
    shapes = json.loads((out / store).read_text()) if (out / store).is_file() else []
    have = [ir["fp"] for _, _, ir in shapes]
    keep = [a for i, a in enumerate(argv[2:], 2) if argv[i - 1] not in ("--witness", "--out")
            and a not in ("--witness", "--out")]  # fmt: skip
    want = [hashlib.sha256(" ".join(keep).encode()).hexdigest()[:8]]
    if os.environ.get("IPROOFS_SASH_STUB_NEW"):
        want.append(os.environ["IPROOFS_SASH_STUB_NEW"])
    new = [w for w in dict.fromkeys(want) if w not in have]
    shapes += [["zk_stub", argv[1], {"fp": w}] for w in new]
    (out / store).write_text(json.dumps(shapes))
    (out / ("gen_zk_stub.cu" if gen else "evaluate_zk_stub.cu")).write_text("\n".join(have + new))
    families = [{"family": "zk_stub", "shapes": len(shapes)}]
    source = opt(argv, "--witness") if "--witness" in argv else "synthetic"
    (out / manifest).write_text(json.dumps({"source": source, "families": families,
                                            "kernels_new_this_run": len(new)}))  # fmt: skip
    return 0


def prover(argv: list[str]) -> int:
    if argv[1] in ("cudaemit", "genemit"):
        return emit(argv)
    if argv[1] == "model-roots":
        # layer.rs L692: each row is labelled with the witness directory it read, as given
        wit = host("/io/state/commit-witness") / "witness_B0_L0"
        roots = [{"layer": 0, "c": 0, "model_root": "ab", "source": f"B6.5 layer witness [{wit}]"}]
        host(opt(argv, "--out")).write_text(json.dumps(roots))
    elif argv[1] == "compose-chunks":
        return compose_chunks(argv)
    elif argv[1] == "boundary-grid":
        outcome = os.environ.get("IPROOFS_SASH_STUB_GRID", "check")
        return grid_of(argv) if outcome == "check" else grid(outcome)
    return 0


def cargo(argv: list[str]) -> int:
    lib = host(os.environ["CARGO_TARGET_DIR"]) / "release/build/stwo-0/out/libstwo_cuda.a"
    lib.parent.mkdir(parents=True, exist_ok=True)
    lib.write_bytes(b"")
    (lib.parents[3] / "zk-prover").write_bytes(b"")  # release/zk-prover, the CUDA backend
    with host("/io/stub-cargo.jsonl").open("a") as f:  # what the build ran beside
        f.write(json.dumps({"commit_witness": host("/io/state/commit-witness").exists()}) + "\n")
    return 0


TOOLS = {"uv": harness, "zk-prover-simd": prover, "zk-prover": prover, "cargo": cargo,
         "nvidia-smi": lambda _: print(os.environ.get("IPROOFS_SASH_STUB_CAP", "9.0")) or 0,
         "cuobjdump": lambda _: print("ELF file 1: libstwo_cuda.1.sm_90.cubin") or 0}  # fmt: skip


def main(argv: list[str]) -> int:
    return TOOLS.get(Path(argv[0]).name, lambda _: 0)(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
