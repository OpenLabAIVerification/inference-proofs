Every prover row runs on one H200, whatever hardware its publisher measures on, unless its publisher documents the model only on several GPUs (then on the fewest H200 that hold that setup), and its cost is the [[held hardware]]'s GPU-seconds for as long as it is held. The [[harness]] measures timing from outside the container [rather than trusting the system's own timers](repo:STANDARD.md#42-table-of-required-figures), and every system is held to the same [statement](/statement). Each model has its own table, and we never rank systems across models ([out of scope](repo:STANDARD.md#13-out-of-scope)): a 400B [[mixture of experts|mixture-of-experts]] model like Llama 4 Maverick and a dense 8B model have very different serving costs and proving scaling curves.

## Fixed before the runs

The [level](/mandate#level) file fixes the models, the request, the prompts and the constants of the checks, the cost and fidelity before any counted session runs. Each run record stores the digests of the constants it used (the prompt set, the request shape, the baseline ladder, the fidelity controls and test) and counts while they equal the file's, so a comment or a new system voids no run ([the level file](repo:STANDARD.md#31-request-and-rungs)). Prompts are 512-token excerpts from Project Gutenberg books, selected using a seed from the [drand public randomness beacon](https://docs.drand.love/) at the first beacon round after the commit that fixed those constants ([prompts](repo:STANDARD.md#32-prompts)). That commit's time came from the committer's own clock (GitHub recorded each one 2 s after it), and we fixed the level three times on 2026-11-11, so three prompt sets were drawn. Every counted run uses the third draw.

We build each system at a full commit hash, and the [[adapter]] passes only settings documented by the system itself. FlashProve runs its upstream commit unchanged. SASH runs a commit from a pull request written by this project's owner that upstream has not merged ([ties](/mandate#ties)).

[The request](/checks#passed) is fixed at 512 prompt tokens and 512 reply tokens. That total (1,024 tokens) fills FlashProve's 1,024-token window and GPT-2's context, and matches the block size used in SASH's own published runs ([request](repo:STANDARD.md#2-terms)).

## The checks

Timing honest runs cannot tell you whether a verifier actually catches a modified model, prompt, or reply. That is why [six checks](/checks#checks) gate entry into the ranking. All six run the publisher's own prover honestly, so they act as sanity checks rather than adversarial audits: they confirm that honest runs verify and that our specific edits get rejected, not that a cheating prover could never forge a proof. Every tampered test is paired with an untouched [honest twin](repo:STANDARD.md#62-controls-model-prompt-reply), and if the honest twin fails to verify, the trial is void.

The [Fidelity check](/checks#fidelity) sets a basic floor against severe model degradation. On Llama 3.1 8B it evaluates 15 replies, so it is a coarse filter.

:::note Not tested
Soundness and weight secrecy are [not tested](/checks#not-tested), because black-box tests cannot distinguish a cryptographic proof from a plain signature ([out of scope](repo:STANDARD.md#13-out-of-scope)). Imagine an operator that simply signs the commitment, prompt, and reply whenever its weights match the commitment. None of our tampering checks would pass a modified input, so external tests alone could not tell those signatures apart from real proofs.
:::

## The figure

:::measured rows
A row with a required figure missing has no position: it is listed as Incomplete, with the figure and the reason, and the gap is ours to close ([required figures](repo:STANDARD.md#41-the-rule)). A figure that records made before STANDARD.md cannot give reads "not recorded before STANDARD.md", with the commit of the text in force.
:::

An exact-match proof certifies only [the committed copy's own greedy reply](/statement#integer-arithmetic), so the system must first generate every reply using that copy. [[multiple|Cost vs serving]] includes that generation: it divides the cost of a [[further reply]] by the cost of serving the same reply, both in held GPU-seconds on H200s. Beside it, [[proving vs serving|Proving vs serving]] leaves the generation out ([required figures](repo:STANDARD.md#42-table-of-required-figures)). Work done once, such as the commit call or a reused setup, is printed apart as [[one-time work]] in held GPU-seconds, never divided by the replies, with the number of replies after which it is at most 5 % of the total.

:::figure session
:::

FlashProve generates replies through its [integer-model package](https://github.com/anthropics/FlashProve/blob/9e2bdd8ff5bf9c62f18263d7dac189b0400b260c/integrations/vllm/integer_model/README.md?plain=1#L18-L19), which runs "greedy decoding, one sequence at a time, one GPU". On the serving side, we measure the baseline at full load, because serving one request at a time would artificially shrink the cost ratio.

:::measured baselines
:::

The serving engine runs with its default settings and three flags, rather than custom tuning. It also serves the publisher's original release precision while provers run quantized copies, so the cost multiple reflects that difference too. Cost is the GPU-seconds a job holds, for as long as it holds them, never weighted by how busy the GPU was; the host's CPUs and memory come with the GPU and are not counted apart. The serving baseline runs on H200s too and is counted per GPU, so each multiple is a ratio of GPU-seconds ([hardware](repo:STANDARD.md#46-the-hardware-a-row-runs-on)).

## Order and the glyph

A row's [position](/checks#order) depends on its proving multiple alone (proving vs serving, the cost proving adds once the reply exists; the whole reply's cost vs serving prints beside it): one row ranks above another only when its proving multiple is at most 0.9 times the other's and its highest session is below the other's lowest, so a position never rests on noise ([ranking](repo:STANDARD.md#9-ranking)). The publisher's stated [[security level]], or "not stated", is printed beside every row and moves no position. Black-box tests cannot distinguish 60 bits of security from 128, and different systems' stated numbers are not directly comparable without recomputing their underlying bounds.

On the [[glyph]], whenever a publisher's documentation is silent on a property, we grade that petal **Not stated**, because users cannot rely on an unstated guarantee. Passing a check never upgrades a petal beyond what the publisher states, since rejecting a few specific edits does not prove soundness. Finally, the glyph never changes a system's ranking position.

## Judgement and changes

Five parameters were chosen by editorial judgement before the runs began:

- the 10 % margin in the [order rule](/checks#order)
- the 5 % tolerance for full load
- the 5 % share of the total that places the one-time work's mark
- three trials per tampered input
- the p < 0.05 significance level for the fidelity test

The cut points for the [Integrity](/checks#unforgeable) petal were adopted on 2026-11-13, after the level was fixed. The 128-bit and 100-bit thresholds follow the Ethereum Foundation's [zkEVM security milestones](https://blog.ethereum.org/2025/12/18/zkevm-security-foundations), while 80 bits falls below what [NIST SP 800-57 Part 1 Rev. 5](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-57pt1r5.pdf) allows. Table 4 of that NIST standard disallows any strength below 112 bits for applying protection and permits 112 bits only through 2030, so both the 80-bit and 100-bit cut points sit below NIST's floor.

On 2026-12-22 we changed how the bits of a bound are counted, after feedback from a cryptographer. We now use the average-case level of [Building Cryptographic Proofs from Hash Functions](https://snargsbook.org), under which 128 bits means a chance of at most q × 2^-128 after q hashes. A part that does not grow with q used to need 128 bits for Met, and now needs 100 ([rule](repo:STANDARD.md#82-integrity-the-stated-bound-on-a-false-reply-being-accepted)). No grade changed that day.

Two rules added after the third draw affected v1.0's rows. FlashProve passed the [Model check](/checks#model) because its prover answered "failed" with no proof when given perturbed weights, [as its documentation specifies](https://github.com/anthropics/FlashProve/blob/9e2bdd8ff5bf9c62f18263d7dac189b0400b260c/prover/docs/ends-in-short.md?plain=1#L126). In v1.0, [two SASH slots](/sash) took later complete sessions because the earlier runs verified with a GPU visible and did not keep their proofs to verify again. Since v1.0 the rules live in one text, [STANDARD.md](repo:STANDARD.md), under which the first complete session of each slot counts and a later one never replaces it.

## Getting a row

Each row pairs one proof system with one model on [the ladder](/), and we choose the models rather than letting entrants pick their own ([rungs](repo:STANDARD.md#31-request-and-rungs)). Because we run all three counted sessions ourselves, external runs can be attached to an issue for reference but do not count as official sessions.

To add a system to the ladder, [open an issue](https://github.com/OpenLabAIVerification/inference-proofs/issues) listing the upstream repository, full commit hash, and supported workloads. The adapter is then contributed by pull request ([Writing an adapter](repo:systems/README.md)). Before any paid run, the system's plan shows how its adapter produces every required figure and check ([before any paid run](repo:STANDARD.md#10-before-any-paid-run)). Systems that prove a different statement or use a different verification mechanism are catalogued below the ladder as not run.

If a tampered input is accepted inside our adapter, the check does not immediately flip to failed. We mark it **not decided**, notify the publisher under [embargo](repo:SECURITY.md), and change the check to failed only after reproducing the same acceptance using the system's own command outside our adapter.
