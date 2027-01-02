#!/usr/bin/env python3
"""A stand-in for upstream's programs at the pin, for CPU tests only: `aip_stub.py <argv...>`.

The commands, files and messages are read from upstream's source, not captured. A "proof" is the
SHA-256 of the weights' commitment, the parameter set, the threshold and the statement, so a changed
input is refused; that says nothing about the real cryptography.

Knobs, IPROOFS_AIP_STUB=<name>: `tie` makes the executor refuse the reply (exit 3), `panic` ends the
verifier with 101, `silent` with 0 and no verdict, `bad-instance` makes it refuse its own instance.
"""

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

KNOB = os.environ.get("IPROOFS_AIP_STUB", "")
argv = sys.argv[1:]
if "python" in Path(argv[0]).name:
    argv = argv[2:] if argv[1] == "-m" else argv[1:]
program, args = Path(argv[0]).name, argv[1:]


def opt(name: str) -> str:
    return args[args.index(name) + 1]


def seal(instance: Path, statement: bytes) -> str:
    i = json.loads(instance.read_text())
    cm = json.loads(Path(i["pin"]).read_text())["cm"]
    return hashlib.sha256(
        f"{cm} {i['f_x']} {i['T']} {i['prompt']}".encode() + statement
    ).hexdigest()


def instance(path: Path, store: str, f_x: str, t: str, prompt: str, n: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pin": f"{store}/cm.json", "f_x": f_x, "T": t, "prompt": prompt,
                                "n": int(n)}))  # fmt: skip


def finish(code: int, **report: object) -> None:
    print(json.dumps(report))
    sys.exit(code)


def tensor(path: Path) -> tuple[float, ...]:
    data = path.read_bytes()
    size = int.from_bytes(data[:8], "little")
    start, end = json.loads(data[8 : 8 + size])["h.0.mlp.c_proj.weight"]["data_offsets"]
    return struct.unpack(f"<{(end - start) // 4}f", data[8 + size + start : 8 + size + end])


if program == "convert_gpt2.py":
    from aip_fixtures import model_bytes

    if (Path(opt("--release")) / "model.safetensors").read_bytes() != model_bytes():
        sys.exit("model.safetensors: sha256 is not the expected one")
    Path(opt("--out")).write_bytes(b"graph" + model_bytes())
elif program == "control_graph.py":
    Path(args[0]).write_bytes(b"graph" + (Path(args[1]) / "model.safetensors").read_bytes())
elif program == "theta-commit":
    out = Path(opt("--out"))
    out.mkdir(parents=True)
    half = 1 << (int(opt("--b-theta")) - 1)
    values = [
        round(w * 2 ** int(opt("--f-theta"))) + half for w in tensor(Path(opt("--safetensors")))
    ]
    data = struct.pack(f"<{len(values)}Q", *values)
    (out / "t_plus.u64").write_bytes(data)
    (out / "cm.json").write_text(json.dumps({"cm": hashlib.sha256(data).hexdigest()}))
elif program == "script.reply":
    first = int(opt("--prompt").split(",")[0])
    print(*[(first + 7 * k) % 50257 for k in range(int(opt("--reply-len")))], sep=",")
elif program == "script.generate":
    (f_x, t), out = opt("--margin-t").split(":"), Path(opt("--out"))
    if "--no-model" in args:  # the verifier's: cm.json is all it may see
        names = [p.name for p in Path(opt("--theta-store")).iterdir()]
        assert names == ["cm.json"], "verify sees more than cm.json"
        out.mkdir(parents=True)
    else:
        source = Path(
            opt("--onnx") if "--onnx" in args else opt("--graph-from") + "/primary_model.onnx"
        )
        if "--onnx" in args:
            weights = source.parent / "stub.safetensors"
            weights.write_bytes(source.read_bytes().removeprefix(b"graph"))
            stored = (Path(opt("--theta-store")) / "t_plus.u64").read_bytes()
            t_plus = struct.unpack(f"<{len(stored) // 8}Q", stored)
            if [round(w * 2**32) + 2**37 for w in tensor(weights)] != list(t_plus):
                sys.exit("AssertionError: entries differ from the store's rounding")
        (out / "exec").mkdir(parents=True)
        (out / "exec/primary_model.onnx").write_bytes(source.read_bytes())
    threshold = f"1/{2 ** -int(t.removeprefix('2^'))}"
    instance(out / f"F{f_x}/instance.json", opt("--theta-store"), f_x, threshold, opt("--prompt"),
             opt("--reply-len"))  # fmt: skip
elif program == "ni-v2-witness":
    if KNOB == "tie":
        finish(3, witness="refused", reason="a committed margin of the claimed reply is below T")
    out = Path(opt("--out"))
    prompt = [int(x) for x in json.loads((out / "instance.json").read_text())["prompt"].split(",")]
    from aip_fixtures import statement_bytes

    (out / "statement.bin").write_bytes(
        statement_bytes(prompt, [int(x) for x in opt("--reply").split(",")])
    )
    (out / "witness.bin").write_bytes(b"witness")
    finish(0, witness="ok")
elif program == "ni-prove":
    made, out = Path(opt("--data-dir")) / opt("--model"), Path(opt("--out"))
    out.mkdir(parents=True)
    statement = (made / "statement.bin").read_bytes()
    (out / "statement.bin").write_bytes(statement)
    (out / "proof.bin").write_text(seal(made / "instance.json", statement))
    finish(0, prover="ok")
elif program == "ni-verify":
    if KNOB == "panic":
        sys.exit(101)
    if KNOB == "silent":
        sys.exit(0)
    if KNOB == "bad-instance":
        finish(1, verdict="reject", reason="instance: no such layout")
    made, given = Path(opt("--data-dir")) / opt("--model") / "instance.json", Path(opt("--in"))
    if not (given / "proof.bin").is_file():
        finish(1, verdict="reject", reason="No such file or directory (os error 2)")
    good = seal(made, (given / "statement.bin").read_bytes()) == (given / "proof.bin").read_text()
    finish(
        0 if good else 1,
        verdict="accept" if good else "reject",
        reason=None if good else "sum-check",
    )
else:
    sys.exit(99)
