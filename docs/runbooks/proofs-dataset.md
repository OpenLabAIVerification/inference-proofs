---
license: other
pretty_name: Inference Proofs, proof bytes
---

# Inference Proofs: proof bytes

The proofs that the Inference Proofs benchmark ran and verified, with the public verifier files of each commitment, so that anyone can verify them again. The run records that name them are in the benchmark's repository: <https://github.com/ai-verification-observatory/inference-proofs>.

## Layout

```
runs/<job folder>/<system>/<run id at the job>/
  proofs/<proof id>/<part>      every part of one proof, as the prover released it
  verifier/<file>               the files the commitment hands to a verifier
```

Each run's record is `published.json` beside its `manifest.json` in the repository (under `results/` or `preview/`). It names this dataset, the revision, the run's folder here, and every proof whose bytes were not kept. No prover file (secret key, weights or witness) is here.

## Checking the bytes

Each part's sha256 is in the run's `manifest.json` (`proofs[].parts[]`), and each verifier file's in `commitment.verifier_files`. A proof's digest is the sha256 of the lines `<part name>\t<sha256 hex>\n`, sorted by name.

## Verifying a proof

Each request and claimed reply are in the run's `run.json` (`proofs[].request_index`, `proofs[].claimed_output`; the prompts come from the level and slot in `manifest.json`), and the commitment ID is in `manifest.json` (`commitment.commitment_id`). Each system's verifier, the command the benchmark ran and its pinned image are in `systems/<system>/README.md` and `systems/<system>/system.yaml` in the repository.
