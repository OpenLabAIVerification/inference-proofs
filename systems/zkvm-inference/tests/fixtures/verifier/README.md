# The verifier's own output, captured

Each case is one call of upstream's build B verifier, `tensor-model-verify`, with its standard output
(`<case>.stdout`), standard error (`<case>.stderr`) and exit code (`<case>.exit`), kept as it printed them.
`tests/test_zkvm_level1.py` maps each onto a verdict (INV-ADAPTER-9: every documented exit code).

- **Upstream:** darshankabariya/zkvm-inference at the pin `a9c634a314c826981f11b99a77555dcd75c5550e`, from
  `git archive` of that commit. The verifier was built with
  `cargo build --release --locked --manifest-path crates/tensor-model-verifier/Cargo.toml` (INTEGRATION.md L82).
- **Image:** none. The verifier needs no GPU, so the cases were captured natively; the maintainers' `images`
  workflow builds the adapter's image (STANDARD.md §11.1), and its digest is not known yet.
- **Machine:** an Apple M4 Pro laptop, macOS, Rust 1.100.0. The verifier needs no GPU.
- **Captured:** 14 Dec 2026. The `accept` call took 0.52 s of wall time, the first call after the build (measured,
  once; not a figure of the row).
- **The proof:** `full.sp1` of upstream's milestone M34, the proof the draft release `v0.2.0` names
  (INTEGRATION.md L106: 1,276,795 bytes, SHA-256 `492416aac42ec150309a2ee47306c2c95707afb6c44735305910e4758b3ca4c0`),
  made on one H200 on 13 Dec 2026 with the program `program.txt` records. Its request is upstream's
  `tests/requests/gpt2-512x512.txt`, whose `commitment` line is `H`,
  `9143b1e2bce40eb7f9b9b18b75967a080bd59d6e7ee972e6bbb3901a8d93500a`; its root `R` is
  `96361072cd714a5d92d06515d21a634db86b13127fc73b3372464f015e687777`. The proof is not stored here.
- **The command:** `tensor-model-verify --proof full.sp1 --request request.txt --root <R>`, per case, in a folder
  holding the two files:

| Case | What was changed | Exit | Verdict |
|---|---|---|---|
| `accept` | nothing | 0 | accept |
| `reply-changed` | reply token 200 of the request, plus one | 1 | reject (`claim-reply`) |
| `prompt-changed` | prompt token 100 of the request, plus one | 1 | reject (`claim-prompt`) |
| `other-root` | `--root 00...01` | 1 | reject (`claim-root`) |
| `other-h` | the request's `commitment` line `00...01` | 0 | accept: `H` is printed and not compared |
| `truncated` | the proof cut to its first 600,000 bytes | 1 | reject (`file`) |
| `bitflip` | bit 4 of byte 700,000 of the proof flipped | 1 | reject (`proof`) |
| `chip-name-newline` | byte 42,191 of the proof, the second `e` of a chip name `Select` (bytes 42,188 to 42,193), made a line break: the reason runs over two lines | 1 | reject (`proof`) |
| `missing` | `--proof` names a file that does not exist | 2 | invalid_call |

The first design's `request` refusal (a request file naming another commitment than the one passed) is gone:
build B's verifier takes `--root` and prints the request's `H` without comparing it (`other-h`), so the adapter
writes `H` from commit's record. The verdict is the first line of standard output that is `VERIFIED` or starts with
`REFUSED `, not the last line: `chip-name-newline` ends with the second line of its reason.
