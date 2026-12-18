# Contributing

Thank you for helping with this project. We run provers and rank the systems that pass six checks within each model's rung ([STANDARD.md §9](STANDARD.md#9-ranking)); we do not build or certify provers ourselves. Before opening a pull request, read [AGENTS.md](AGENTS.md) (which applies to both human contributors and coding agents) and the sections of [STANDARD.md](STANDARD.md) your change touches.

## Issues

- Open an issue to report a bug, ask a question, or make a proposal. Include what you observed, what you expected, and the relevant commit, image digest, or run ID.
- Do not report a security vulnerability or a verifier that accepts a tampered proof in a public issue. Follow [SECURITY.md](SECURITY.md) instead.

## Pull requests

- Explain clearly what changed and why.
- A change to what is measured, how, or what a check decides changes `STANDARD.md` in the same pull request. Other changes need no text there: the commit message is their record.

## Running jobs

Every paid job starts from `docs/runbooks/hf-job.sh launch`, which refuses it unless the system's plan (`systems/<name>/plan.yaml`) is complete ([STANDARD.md §10](STANDARD.md#10-before-any-paid-run), [§13](STANDARD.md#13-what-the-repository-enforces)). [docs/runbooks/hf-jobs.md](docs/runbooks/hf-jobs.md) covers the one-time setup.

A run can record who executed it, as self-declared by the runner, via `iproofs run ... --runner HANDLE --runner-org ORG --affiliated SYSTEM` or the environment variables `IPROOFS_RUNNER`, `IPROOFS_RUNNER_ORG`, and `IPROOFS_RUNNER_SYSTEMS` (comma-separated). Only the handle, organisation, and system IDs are stored; never include an account name or host identifier (AGENTS.md rule 7).

## Editing claim cards

A claim card records what a system's documentation states at the pinned commit, with a source link for every stated field and "not stated" wherever the documentation is silent ([STANDARD.md §4.4](STANDARD.md#44-statements)). Running `uv run iproofs validate` checks every card against its schema, its cited sources, and the commit pin in `system.yaml`.

## Tests and CI

- Every adapter must include a CPU-only test against stored fixtures, every schema must include a valid example, and every derived figure must include a test against a hand-computed case.
- Before pushing, run `ruff check`, `ruff format --check` and the tests of what you touched; CI runs the rest. `make ci` runs the same commands as `.github/workflows/ci.yml`. [STANDARD.md §13](STANDARD.md#13-what-the-repository-enforces) lists the gates that protect a number.
- `uv run iproofs validate` runs the repository tree gates (schemas, cross-references, append-only results, file sizes, canonical JSON, derived recomputation, labels, policy, pins, and secrets) and outputs one line per failure. Pass `--format json` for machine-readable output, and `--changed-since origin/main` to include the append-only check against a base branch.
- Any intermittent test failure is a bug. On its first occurrence, open an issue with the failing log; within 7 days, either fix the test or quarantine it with `@pytest.mark.quarantine(issue=<n>)`. A quarantined test still runs in CI but does not block a merge, and the CI job summary lists it. A test quarantined for more than 30 days fails `harness/tests/repo/test_quarantine.py`: fix it or delete it.
- Failing tests are never retried automatically: no rerun plugin or `flaky` marker is allowed, and the same test checks it.
- Neutral language (AGENTS.md rule 10) is enforced by authors and reviewers rather than an automated gate.
- GPU workloads run on dedicated GPU hosts, never in hosted CI.

## Releases

A release is a selection of stored records, never a rerun ([STANDARD.md §11.2](STANDARD.md#112-what-stays-valid), [§12](STANDARD.md#12-publication)). `uv run iproofs release board <release>` writes `releases/<release>/board.json`, which names the commit of `STANDARD.md` it follows; `uv run iproofs site data --board releases/<release>/board.json` writes the site's data from it. The release report follows [reports/TEMPLATE.md](reports/TEMPLATE.md). Move the `Unreleased` entries of [CHANGELOG.md](CHANGELOG.md) under the release's heading and tag the commit `v<release>`. A published release is never edited.

## Licences

Code is licensed under Apache-2.0, while specifications, data, results, and reports are licensed under CC BY 4.0 (see the licence section of [README.md](README.md)). By contributing, you agree to license your contribution under these terms.

## Conduct

Everyone participating in this project is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
