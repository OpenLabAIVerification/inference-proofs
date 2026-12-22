# Paper

`inference-proofs-methodology` (`.md`, `.tex`, `.pdf`): how the benchmark measures and grades provers, for a reader new to it. Section 1, the five criteria and their grades, reads on its own. The rules in force are in [STANDARD.md](../STANDARD.md); where they differ, the standard holds.

Edit the `.md`, then run `python3 paper/build.py` (pandoc and [tectonic](https://tectonic-typesetting.github.io)). It writes the board's figures into the `.md` from `web/app/data/ip.json`, then the `.tex` and the `.pdf`. Run it again when the board changes.

The first edition (November 2026) and the RFCs it cites are in git history at commit `f83961b4d85957f14611dc7be29d85eec8e8b89e`.
