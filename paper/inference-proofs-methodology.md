# Inference Proofs: how the benchmark measures and grades provers

AI Verification Observatory and Inference Proofs contributors. Second edition, December 2026.

A prover of language-model inference produces, with a reply, a proof that a committed model wrote it. Inference Proofs runs such provers on open-weights models, checks their proofs, and prints what proving costs. This paper explains the method. The rules themselves are in [STANDARD.md](https://github.com/OpenLabAIVerification/inference-proofs/blob/main/STANDARD.md), which is the source of truth: a "§" below cites one of its sections, and where this paper and the standard differ, the standard holds.

<!-- board:headline -->

On the v1.0 board, with data through 2026-12-20, 4 provers run on 3 models. Proving one reply costs, as a multiple of serving it: 3.941 times for FlashProve 2 on Llama 4 Maverick, 24,145 times for SASH on Llama 3.1 8B, 4,593 times for zkvm-inference on GPT-2, and 66,063 times for DeepProve on GPT-2. Figures on different models are not compared.

<!-- /board -->

This edition replaces the one of November 2026, which described a board of two provers under rules since rewritten. Section 9 says what changed.

## 1. The five criteria, in short

*This section reads on its own.*

Each prover gets five grades, one per criterion. A grade says how far the prover is from what a customer or a provider would want from it. The grades are never added up, and they do not move a prover's rank, which follows cost alone (§9).

Four of the criteria grade what the publisher of the prover has written, at the exact version we run. Fidelity grades our own test. Three rules hold for every prover:

- **Silence is "Not stated".** We do not guess a property from the name of a technique.
- **A grade that rests on our reading stops at Mostly met.** If no sentence of the publisher says it outright, a sentence that does is what is missing.
- **Our tests can only lower a grade.** A failed check turns its criterion to Failed. A passed one proves nothing about security, so it raises nothing.

The scale runs from Not met to Met. Three grades stand off it: **Not stated**, **Failed** (one of our checks, or our rebuild of a formal proof, failed) and **Not decided** (we have not finished our part). A new version of a prover, or a new document, counts once we run the prover at the commit that holds it.

### Integrity: could a fake reply pass verification?

It protects the customer. It grades the stated bound on the chance that a false reply is accepted. A bound of "128 bits" means that an attacker who computes q hashes succeeds with a chance of at most q × 2^-128 (§8.2). A bound *covers the run* when it holds against any prover, for the parameters, the files and the batch we run, for one reply, and for the verifier program we run.

| Grade | What it needs | To reach the next grade |
|------------|------------------------------------|------------------------------------|
| Met | A proved bound that covers the run, 128 bits or more, and 100 or more in a term that does not grow with q | |
| Mostly met | A proved bound that covers the run, 100 bits or more in every term; or a Met bound that rests on our reading | Bring the bound to 128 bits, and state each condition in a sentence |
| Partly met | A stated bound that is only conjectured (100 bits or more), or is not shown to cover the run, or is proved with a term between 80 and 99 bits | Prove the bound, show that its conditions hold for the files we run, state it for one reply and for the verifier we run, with 100 bits or more |
| Not met | A bound against a weaker attacker only, or a term under 80 bits, or an unproved bound under 100 bits | State a bound against any prover: 100 bits if conjectured, 80 if proved |
| Not stated | No bound with its exponents in the documents | Publish one |
| Failed | Our Model, Prompt or Reply check failed | Reject the altered input |

### Confidentiality: does a proof keep the model weights secret?

It protects the provider. It is about the weights only: whether a customer's prompt stays private is outside this benchmark.

| Grade | What it needs | To reach the next grade |
|------------|------------------------------------|------------------------------------|
| Met | Zero knowledge proved for the configuration we run, the programs stated to implement it, and a published list of what a verifier sees that holds nothing depending on the weights | |
| Mostly met | A proved zero-knowledge theorem with one of those conditions missing, or resting on our reading | Extend the theorem to the configuration run, state that the programs implement it, publish the list, and remove from it what depends on the weights |
| Partly met | A statement that proofs hide the weights, with no theorem | Prove zero knowledge |
| Not met | The verifier receives the weights, or the publisher says that proofs do not hide them | Hide them, and say so |
| Not stated | Nothing on hiding the weights in the documents | State whether a proof hides them |
| Failed | Our Verify without weights check failed | Verify without a model file |

### Fidelity: does the proved model answer like the original?

It protects the customer. Provers usually prove a compressed copy of the model. We feed each proved reply to the original model and count how often its first choice is the token that was proved: the *token match*. The yardsticks are copies everyone knows, scored the same way: the original run a second time, its standard 8-bit copy and its standard 4-bit copy. "Above" means shown by a statistical test (Section 5), not merely higher.

| Grade | What it needs | To reach the next grade |
|------------|------------------------------------|------------------------------------|
| Met | Above the midpoint between the original run again and the 8-bit copy | |
| Mostly met | Above the midpoint between the 8-bit and the 4-bit copies | Prove a copy closer to the original than its 8-bit copy is |
| Partly met | Passes the Fidelity check, but is not shown above that midpoint; or its proof accepts replies other than the model's first choices; or a yardstick could not be scored | Prove a copy closer to the original than its 4-bit copy is, and accept only the model's own choices |
| Failed | A deliberately damaged copy scores above the prover | Prove a copy closer to the original |
| Not decided | Neither the prover nor the damaged copy is shown above the other, or the scoring is not finished | |

### Formally verified: has a proof assistant checked that fake replies are rejected?

It protects the customer. It grades how far a machine-checked proof reaches, from an idea on paper to the program we run. A grade counts only after we have rebuilt the publisher's proof ourselves.

| Grade | What it needs | To reach the next grade |
|------------|------------------------------------|------------------------------------|
| Met | The proof covers the verifier program we run, from the bytes it reads to its verdict, and lists what it trusts | |
| Mostly met | It covers the protocol together with the model's computation, or the verifier program with gaps | Close the gaps: cover the code that reads the input, and list what is trusted |
| Partly met | It covers part of the protocol, or the protocol without the model; or its conclusion is not about the model; or it uses axioms beyond the standard ones | Prove a conclusion about the model's computation, on the standard axioms alone |
| Not met | The publisher says that nothing is machine-checked | Machine-check a part of the protocol |
| Not stated | No machine-checked proof named in the documents | Name one |
| Failed | Our rebuild failed, or found axioms that were not declared | Publish a proof that builds at its pinned version |
| Not decided | A proof is claimed and our rebuild is not finished | |

### Trust assumptions: does checking rely on a trusted setup or party?

It protects the customer. It grades what the verifier's verdict rests on besides cryptography.

| Grade | What it needs | To reach the next grade |
|------------|------------------------------------|------------------------------------|
| Met | A statement that soundness rests on cryptography alone, and that no setup produced a secret | |
| Mostly met | An open setup ceremony, safe if one participant was honest; or a Met case that rests on our reading | Use a design with no secret setup, and say so in a sentence |
| Partly met | One honest party among a fixed group, or proofs that only a chosen verifier can check | Open the ceremony to anyone, and make proofs publicly checkable |
| Not met | A setup made by one party, or trust in a hardware key or another key | Replace that party or key |
| Not stated | Nothing on what soundness rests on | State it |

### Where the provers stand

<!-- board:grades -->

| Prover | Integrity | Confidentiality | Fidelity | Formally verified | Trust assumptions |
| ------------------ | -------------- | ----------------- | -------------- | ------------------ | ------------------- |
| FlashProve 2 | Partly met | Mostly met | Mostly met | Mostly met | Mostly met |
| SASH | Partly met | Not stated | Partly met | Not stated | Mostly met |
| zkvm-inference | Partly met | Not met | Met | Not stated | Met |
| DeepProve | Not stated | Not stated | Met | Not stated | Mostly met |

<!-- /board -->

Section 7 gives the reason for each grade.

## 2. What is measured

A person sends a prompt to a provider and gets a reply. They cannot see whether the provider ran the model it advertises, a smaller one, or changed the reply afterwards. With a proof of inference, the provider publishes a commitment to its model in advance, a short string that fixes the weights without showing them. Each reply then comes with a proof, and anyone can check that proof against the commitment, without the weights and without a GPU.

Publishers of provers report their own figures, each on a model, a machine and a request of their choice, so the figures cannot be set side by side. One counts the tokens of a prompt, another those of a reply; one includes writing the reply, another does not. Inference Proofs gives every prover the same request on the same model and measures three things (§1.1):

1. **Cost.** How many times more proving a reply costs than serving it without a proof.
2. **Checks.** Whether the proof stands up to six tests that we run.
3. **Fidelity.** How close the proved replies are to those of the publisher's own model.

It does not try to forge proofs, does not certify any prover, and does not compare across models (§1.3). A prover that passes every check is a prover whose proof behaved as it should under those checks. That is not a finding that it is secure.

### Which systems are run

A system is run when it produces a proof, when its documents say that an accepted proof means the reply is the committed model's output, when a public verifier can check a stored proof against a commitment we hold, when its licence allows it, and when it has a configuration for the request (§1.4). Every other system is listed with the first condition it misses, quoted from its own documents (Appendix A). Many of them do something else on purpose, such as attesting hardware or re-running the model: being listed there is not a fault.

### Why tests cannot settle security

The repository holds a small program, `systems/fake`, that shows the limit of testing. It runs the model honestly and returns, in place of a proof, a keyed hash of the prompt and the reply, whose key is computed from the weights. Change the weights, the prompt or the reply, and the hash no longer matches. It passes all six checks. Yet its verifier holds the key, so anyone who can verify can also forge.

No test of a prover's outputs tells such a program from a proof system. What keeps it off the board is the second condition above: no document states, or could honestly state, that an accepted hash means the model wrote the reply. This is also why four of the five criteria grade documents and theorems. They are where a claim of security is made.

## 3. The request and the machines

**The request.** Every prover gets prompts of 512 tokens and proves replies of 512 tokens, each token being the model's first choice (§3.1). The verifier must check every token of the reply. The prompts are windows of public texts, drawn with a seed from a public randomness beacon, so that neither we nor a publisher chose them (§3.2). A prover whose verifier demands a start token gets it, and one whose documented writer stops at the model's end tokens proves the replies it writes. Both cases are declared, quoted and printed.

**The models.** Three open-weights models, of 400, 8 and 0.124 billion parameters: Llama 4 Maverick, Llama 3.1 8B and GPT-2. They were chosen because provers that can be run exist for them. We never compress a model for a prover: it commits to the copy that its publisher documents.

**The prover's machine.** One NVIDIA H200 GPU for every prover (§4.6). A prover documented on several GPUs only gets the fewest H200s that hold its documented setup: eight for FlashProve. Cost counts every GPU held, for as long as it is held, busy or not.

**The prover itself.** Its public version at a full commit hash, in a container, with no change to its source. An adapter calls the prover's own commands and nothing more. Where its documentation offers a choice, we take the one it names as default (§4.7).

**Sessions.** A prover runs three counted sessions, each on its own prompts, from a cold start. The first complete session of each slot counts, and a later, better one never replaces it (§5.1). Every figure is given with its lowest and highest session.

## 4. The cost figures

The unit is the *held GPU-second*: one H200 held for one second.

**Serving, the baseline.** vLLM, an engine that providers use, serves the original model on the fewest H200s that hold it. We raise the number of simultaneous requests step by step and take the load at which a reply is cheapest, within 5 % (§4.5).

**Proving vs serving** is the figure on the front of a prover's card, and the one that ranks. It is the GPU-seconds spent proving one more reply, divided by the GPU-seconds of serving one. It leaves out two things, each printed beside it:

- *Writing the reply.* Provers write their replies with code of their own, often far slower than a serving engine. "Generating and proving vs serving" includes it. A provider could serve with its usual engine and prove afterwards, if the two agree on every token.
- *One-time work*: committing to the model, making keys, loading them. It is done once and reused by every reply. We print its GPU-seconds, and the number of replies after which it is at most 5 % of the total.

The harness times each call from outside with its own clock. A prover that writes and proves in one call reports how the call divides, and the division is used only if its parts add up to our own timing within 1 % (§4.3).

**A reply that is refused is not free.** When a prover's own verifier refuses one of its replies, the reply counts in no figure, and the time spent on it is charged to the accepted ones (§5.1).

**Verify time and proof size** are what the person who checks a reply bears. Verification is timed on a machine with 16 CPUs and no GPU. Both are given per reply: when one proof covers several replies, its size is divided among them.

**Rank.** Provers on the same model are ordered by proving vs serving. One is placed above another only if its multiple is at least 10 % lower and its highest session is below the other's lowest; otherwise they share a position (§9). Order is computed from the stored figures, never from printed ones (§12).

## 5. The six checks

A prover is ranked when it holds all six checks (§6) and every required figure was measured (§4.1). The model commitment and the reply given to the verifier always come from our own record, never from files sent along with the proof. Otherwise a cheating provider could commit to another model and send the matching commitment.

| Check | What we do | Holds when |
|-----------------|------------------------------------------|---------------------------------|
| Run | Run the published prover, unchanged, for three cold-start sessions | Each slot has a complete session |
| Model | Change one stored weight by the smallest step, then prove with it; also check an honest proof against the changed model's commitment | No such proof is accepted, 3 times of 3 each |
| Prompt | Change one token of the prompt | The proof is refused, 3 of 3 |
| Reply | Change the first, the last and one inner token of the reply | The proof is refused, 3 of 3 at each place, and every accepted proof covers every token |
| Verify without weights | Verify with no GPU and no model file on the machine, and trace every file opened | Every verdict is reached that way |
| Fidelity | Score the proved replies against the original model | They score above a deliberately damaged copy |

Each altered trial is paired with an honest one that must be accepted, so a verifier that refuses everything does not pass. If an altered input is accepted, we repeat it with the prover's own command, outside our adapter, before printing "failed" (§6.5): a mistake of ours must not be published as a broken prover. A check that could not be completed is "not decided", with its cause, and the prover is not ranked until it is.

**How Fidelity is scored** (§7). The original model reads the prompt and the proved tokens so far, and we note whether its first choice is the next proved token. Reading the proved tokens matters: comparing two replies word by word stops at the first difference, and says nothing of the hundreds of tokens after it. Once a reply starts to loop, any copy predicts the next token, so positions inside a loop are left out.

The *pass bar* is the damaged copy with the highest score on that model, among a 3-bit copy, a 2-bit copy, the model with one block in four removed, and a smaller model. The test pairs the replies by prompt, then asks how often a difference as large would appear if the sign of each pair's difference were decided by a coin. Below 5 %, the prover is shown above the bar. The same test, against the midpoints of Section 1, sets the Fidelity grade.

## 6. How the statements are graded

For each prover, a file quotes the facts the four statement criteria need: the bound, who it holds against, what the zero-knowledge theorem covers, what the formal proof reaches, what the setup trusts. Each quote is a passage of a file at the commit we run, with its link, and a program checks that the passage is there (§4.4). The grade is then computed from those facts by fixed rules (§8). Nobody types a grade.

The judgement lies in choosing the quotes. When a fact is not said in a sentence but follows from several, it is marked "read as", its quotes are shown, and the criterion stops at Mostly met.

**The thresholds.** 128 and 100 bits are the milestones that the Ethereum Foundation set for its own provers, and 80 lies below the 112 bits that NIST keeps as its floor (§8.2). They are applied to the exponents as the publisher states them. We print the statement and do not recompute it.

**The formal proof is rebuilt.** Where a publisher states a machine-checked proof, we run its checking command once, at its pinned version, and record the result and the axioms it reports (§8.5). A successful rebuild shows that the proof checks. It does not show that its definitions say what a reader would expect, and no outside reader has reviewed that yet.

## 7. The board

### Cost

A multiple is given with its lowest and highest session, over three sessions. Positions are inside one model.

<!-- board:cost -->

| Prover | Model | Position on the model | Proving vs serving | Generating and proving vs serving |
| ---------------- | ---------------- | ----------- | ---------------------------- | ----------------------------- |
| FlashProve 2 | Llama 4 Maverick | 1 | 3.941 (3.908 to 3.981) × | 76.01 (75.12 to 76.72) × |
| SASH | Llama 3.1 8B | 1 | 24,145 (24,114 to 24,190) × | 26,414 (26,393 to 26,453) × |
| zkvm-inference | GPT-2 | 1 | 4,593 (4,409 to 4,739) × | 4,835 (4,618 to 5,001) × |
| DeepProve | GPT-2 | 2 | 66,063 (65,001 to 66,691) × | 72,077 (70,866 to 72,757) × |

<!-- /board -->

The same in held GPU-seconds a reply, and in all for the one-time work. The serving baseline is one run.

<!-- board:seconds -->

| Prover | Serving a reply | Generating a reply | Proving a reply | One-time work | Replies until one-time work is 5 % |
| --------------- | ----------- | -------------------- | -------------------- | --------------------- | ------------- |
| FlashProve 2 | 0.1918 | 13.83 (13.66 to 13.96) | 0.7560 (0.7496 to 0.7637) | 27,496 (27,161 to 28,159) | 35,827 |
| SASH | 0.04311 | 97.84 (97.53 to 98.41) | 1,041 (1,040 to 1,043) | 4,951 (4,951 to 4,951) | 83 |
| zkvm-inference | 0.01381 | 3.343 (2.877 to 3.613) | 63.41 (60.87 to 65.43) | 44.33 (42.27 to 45.67) | 13 |
| DeepProve | 0.01381 | 83.03 (80.98 to 84.36) | 912.0 (897.4 to 920.7) | 396.0 (395.5 to 396.9) | 8 |

<!-- /board -->

What the person who checks a reply bears, how many replies one proof covers, and the GPUs held to prove:

<!-- board:check -->

| Prover | Proof size a reply, MB | Verify time a reply, s | Replies per proof | Held to prove |
| ----------------- | ---------------------------- | ---------------------------- | ------------- | -------------- |
| FlashProve 2 | 22.99 (22.99 to 23.00) | 4.906 (4.838 to 4.982) | 120 | 8 × H200 |
| SASH | 3,909 (3,902 to 3,912) | 1,370 (1,291 to 1,474) | 1 | 1 × H200 |
| zkvm-inference | 1.277 (1.277 to 1.277) | 0.2149 (0.2097 to 0.2187) | 1 | 1 × H200 |
| DeepProve | 13.48 (13.48 to 13.48) | 6.192 (6.061 to 6.429) | 1 | 1 × H200 |

<!-- /board -->

These figures have their conditions. FlashProve proves 120 replies at once, on eight GPUs, and its proving cost a reply depends on that number; the others prove replies one by one. The multiples also have different denominators: a small model is cheap to serve, which makes the same proving work a larger multiple. This is one reason why nothing is ranked across models.

### Fidelity

The token match with its 95 % interval, the number of replies scored, then the same score for the copies of the original.

<!-- board:fidelity -->

| Prover | Token match, % | Replies | Original run again | 8-bit copy | 4-bit copy | Pass bar |
| ---------------- | ------------------------ | ---------- | -------------- | ------------ | ------------ | ------------ |
| FlashProve 2 | 96.8 (96.7 to 97.0) | 358 | 99.0 | 96.1 | 85.0 | 69.9 |
| SASH | 89.6 (87.4 to 91.7) | 15 | 100.0 | 98.2 | 87.1 | 74.2 |
| zkvm-inference | 98.9 (97.6 to 99.5) | 15 | 99.9 | 87.0 | 73.6 | 66.6 |
| DeepProve | 99.9 (99.6 to 100.0) | 15 | 99.9 | 87.0 | 73.6 | 66.6 |

<!-- /board -->

The table pools the tokens of all replies. The grades below average reply by reply, as the test does, so their percentages can differ by a few tenths.

### Why each grade

<!-- board:reasons -->

**FlashProve 2** on Llama 4 Maverick:

- Integrity, Partly met: not shown to cover this row: its conditions not shown to hold for the row's files; stated bound: at most q/2^128 + 2^-119 per reply, stated for the Lean verifier.
- Confidentiality, Mostly met: zero knowledge (statistical, random-oracle model) proved for the protocol only; only expected of the programs the row runs; 1 listed value depends on the weights.
- Fidelity, Mostly met: shown above 90.5 %, halfway between the 8-bit copy (96.1 %) and the 4-bit copy (85.0 %); not shown above 97.5 %, halfway between the original run again (99.0 %) and the 8-bit copy (96.1 %); this row's proved tokens are the 16-bit original's top choice at 96.8 % of fresh positions, on average over its replies.
- Formally verified, Mostly met: built at c0b9013: the verifier code this row runs, with gaps (input-reading code outside the proof); it is stated for fv, which this row runs; statement not reviewed by an outside Lean reader.
- Trust assumptions, Mostly met: cryptography only, as we read the publisher: no setup produced a secret; no quoted sentence says so in words, so Mostly met at most.

**SASH** on Llama 3.1 8B:

- Integrity, Partly met: not shown to cover this row: not stated for boundary-grid \-\-verify, the verifier this row runs; conjectured, not proved; not said which provers it holds against; not per reply; its conditions not shown to hold for the row's files; stated bound: 100 conjectured bits per part of a proof.
- Confidentiality, Not stated: not stated in the publisher's documents read at the pinned commit.
- Fidelity, Partly met: not shown above 92.7 %, halfway between the 8-bit copy (98.4 %) and the 4-bit copy (87.1 %); this row's proved tokens are the 16-bit original's top choice at 90.0 % of fresh positions, on average over its replies.
- Formally verified, Not stated: not stated in the publisher's documents read at the pinned commit.
- Trust assumptions, Mostly met: cryptography only, as we read the publisher: no setup produced a secret; no quoted sentence says so in words, so Mostly met at most.

**zkvm-inference** on GPT-2:

- Integrity, Partly met: not shown to cover this row: conjectured, not proved; its conditions not shown to hold for the row's files; stated bound: at most Q x 2^-100.25 + Q^2 x 2^-247.9 + e_SP1 per proof, stated for crates/tensor-model-verifier.
- Confidentiality, Not met: stated not to hide the weights.
- Fidelity, Met: shown above 93.2 %, halfway between the original run again (99.9 %) and the 8-bit copy (86.4 %); this row's proved tokens are the 32-bit original's top choice at 98.6 % of fresh positions, on average over its replies.
- Formally verified, Not stated: not stated in the publisher's documents read at the pinned commit.
- Trust assumptions, Met: stated to rest on cryptographic assumptions alone, with no setup that produced a secret.

**DeepProve** on GPT-2:

- Integrity, Not stated: not stated in the publisher's documents read at the pinned commit.
- Confidentiality, Not stated: not stated in the publisher's documents read at the pinned commit.
- Fidelity, Met: shown above 93.2 %, halfway between the original run again (99.9 %) and the 8-bit copy (86.4 %); this row's proved tokens are the 32-bit original's top choice at 99.9 % of fresh positions, on average over its replies.
- Formally verified, Not stated: not stated in the publisher's documents read at the pinned commit.
- Trust assumptions, Mostly met: soundness rests on an open setup ceremony whose secret stays unknown if one participant was honest.

<!-- /board -->

## 8. What the runs taught

Several rules exist because a run went wrong without them.

- **A prompt nobody chose found a bug.** SASH's published version stopped on one of the drawn prompts, where a value overflowed by one bit. Hand-picked prompts had not shown it. Such a refusal is recorded and fails the Run check (§5.1).
- **Altering a part nobody reads proves nothing.** An early trial changed bytes of a proof that the verifier never opens, and the proof was rightly accepted. An altered trial must change something the verifier reads.
- **Matching the first tokens separated nothing.** The first fidelity measure counted the tokens before the first difference. On GPT-2, one prompt on which every copy agreed held all the averages together. The token match replaced it (§7.2).
- **Tracing slows a verifier.** Watching which files a verifier opens made one several times slower. The traced call and the timed call are now two calls (§6.4).
- **A verifier may refuse its own prover's reply.** FlashProve's writer cut two replies of 360 short, and its verifier did not accept them. A rule that every reply be accepted would have made the session impossible to complete, since fixed prompts give the same replies again. The count is printed, and the accepted replies bear the cost (§5.1).

## 9. What changed since the first edition

The first edition, of November 2026, printed 1,317× for FlashProve on Llama 4 Maverick. The board now prints a far smaller multiple. The two are not the same quantity, and the drop is not a measure of the prover's progress alone:

- **The definition.** 1,317× covered a whole session: committing to the model, writing the replies and proving them. The headline is now proving alone, for one more reply. Writing the reply and the one-time work are printed beside it.
- **The prover.** The board ranks FlashProve 2 (0.20.0) in place of version 0.16.0, which stays on it as FlashProve 1, an earlier version with no position.
- **The conditions.** 120 replies a proof in place of 24, on eight H200s in place of one.

Also changed: one text, STANDARD.md, replaces the eighteen RFCs that the first edition cites; two provers of GPT-2 joined; the token match replaced matching first tokens, in the check and in the criterion; and rank follows proving vs serving. The first edition and the RFCs stay in the [repository's history](https://github.com/OpenLabAIVerification/inference-proofs/commits/main/paper), and the records of the runs it describes are kept.

## 10. Limits, and who has a stake

**Limits of the method.**

- The benchmark does not test security. It grades what publishers state and prove, and a statement can be wrong.
- One team ran every session. Nobody else has reproduced them yet.
- Each model has one or two provers, so the ranking has been little exercised.
- Llama 3.1 8B and GPT-2 rest on 15 replies each. The intervals are wide, and a small difference between copies may not show.
- One request shape, on one type of GPU. A prover built for long prompts, for CPUs or for other GPUs may compare differently.
- Rank follows the provider's cost alone. A prover could spend less by making proofs larger or slower to check; proof size and verify time are printed beside the multiple for that reason.
- Open-weights models only, and first-choice replies only. Replies drawn at random and the privacy of prompts are not covered.
- The fidelity score comes from code that we run. It is not part of any proof.

**Who has a stake.**

- The standard, the harness and this paper were written with Claude, a model made by Anthropic, which also publishes FlashProve. Choices such as the grading rules could favour it without anyone intending so. The rules and their history are public so that this can be examined.
- SASH runs at a proposed change to its code, written by this project's owner and not merged by SASH, because its published version refuses one of the prompts. The prover's page says so.
- The project's partners, listed on its site, include SASH and Lagrange, which publish provers on the board, and Attestable, whose prover is listed in Appendix A.

A publisher who finds a quote misread or a configuration wrong can open an issue on the repository. A correction is a new record; the old one stays.

## Appendix A. The systems not run

Each with the first condition it misses (§1.4). The link on a name opens the source.

<!-- board:census -->

| System | Reason | What its documents say, or lack |
| ------------------ | ---------------------- | ------------------------------------------------------------ |
| [opML](https://github.com/ora-io/opml/blob/2fa43311a4a95bcd96f5092d0a3b34e84da49eb0/README.md?plain=1#L20) | another kind of check | Uses optimistic fault proofs: "the challenge game and single step verification". |
| [Private ML SDK](https://github.com/nearai/private-ml-sdk/blob/25c25025c556ab2f797eeda3bab433f38a8ffb7a/e2e/README.md?plain=1#L71) | another kind of check | Verifies via a hardware signature over the SHA-256 hashes of the HTTP request and response bodies rather than generating a cryptographic proof. |
| [Tinfoil](https://docs.tinfoil.sh/verification/attestation-architecture) | another kind of check | Relies on hardware enclave attestation as described in its architecture docs rather than generating a cryptographic proof (checked 2026-11-08). |
| [TOPLOC](https://github.com/PrimeIntellect-ai/toploc-experiments/blob/1d8323203dbec04873a0b1a0530c6bcaa80233bf/README.md?plain=1#L23) | another kind of check | Uses activation fingerprints rather than a proof: its validator "Validates against predefined error thresholds". |
| [Verde (with RepOps)](https://arxiv.org/abs/2502.19405) | another kind of check | Uses refereed re-execution: "we design Verde, a dispute arbitration protocol". |
| [VerInf](https://github.com/JamesPetrie/VerInf/blob/7947bb9a6c7ec86ea97927c76370b3920b6269f6/README.md?plain=1#L5) | a different statement | It "certifies an observed output stream against a committed integer model", "proving similarity rather than exact reproduction". |
| [zkGPT](https://web.archive.org/web/20250902071715/https://eprint.iacr.org/2025/1184.pdf) | a different statement | Omits token generation from the proof (Appendix A): "we omit proving the final linear projection and the token generation procedure" (archived copy from 2025-09-02). |
| [Attestable prover](https://attestable.com/blog/proving-llms-scale) | no public verifier | No public repository: the blog post describes "a standalone CPU verifier" without linking to source code (checked 2026-11-15). |
| [JOLT Atlas](https://github.com/ICME-Lab/jolt-atlas/blob/329b21efa6f6a74355e6096cf27c3e0cc7dfc226/README.md?plain=1#L19-L20) | no public verifier | Its single binary (the prove example) "proves and verifies any model in the zoo", with no standalone verifier at 329b21ef for checking a stored proof. |
| [NanoZK](https://arxiv.org/abs/2603.18046) | no public verifier | No public code: the paper does not link to a repository (checked 2026-11-15). |
| [zkLLM](https://github.com/jvhs0706/zkllm-ccs2024/blob/993311ea8e2346b90efacb35337b2e3cfe0d6f8d/README.md?plain=1#L9) | no public verifier | Interactive prototype without a standalone verifier: "the prover and verifier works are implemented side-by-side for each component". |
| [zkPyTorch](https://eprint.iacr.org/2025/535) | no public verifier | No public code: neither the paper nor polyhedra.network links to a repository (checked 2026-11-08). |
| [EZKL](https://github.com/zkonduit/ezkl/tree/e196b111c1bafaa61b92ae431cd3c3fe9371da05) | licence | No licence file at the root of the repository at e196b111. |
| [JSTprove](https://github.com/inference-labs-inc/JSTprove/blob/7c3cbbee83aaa01adde700673f00e317a4e902f9/LICENSE#L13) | licence | Its licence: "NO USE RIGHTS ARE GRANTED BY THIS LICENSE." |
| [LuminAIR](https://github.com/gizatechxyz/LuminAIR/blob/9026bd3d0934a35479e6b3b76353a6ac5facd9e8/README.md) | no configuration at the request | The README demonstrates general computational graph proofs and lists no language-model configuration (checked at 9026bd3d). |
| [Remainder (Community Edition)](https://github.com/worldcoin/Remainder_CE/blob/5687fe7f3a077c75c374422ef79f22e3860de9c1/README.md) | no configuration at the request | A general-purpose GKR prover; its README lists no language-model circuit or configuration (checked at 5687fe7f). |
| [ZKML](https://github.com/ddkang/zkml/blob/43789582671f16148dd02cbac5654f462d4fe3e4/README.md) | no configuration at the request | Demonstrates single forward-pass proofs without autoregressive reply generation; its only language-model example is a distilled GPT-2 (checked at 43789582). |
| [ZKTorch](https://github.com/uiuc-kang-lab/zk-torch/blob/63b9c68960f3ca84026d89428dd6d8129e930d53/README.md) | no configuration at the request | Proves model execution without specifying autoregressive token generation or a Level 1 model configuration (checked at 63b9c689). |

<!-- /board -->

## Appendix B. What the board ran

<!-- board:pins -->

| Prover | Model | Upstream commit |
| ------------------------------ | ------------------------------ | ---------------------------------------- |
| FlashProve 2 | Llama 4 Maverick | [`c0b901329435`](https://github.com/anthropics/FlashProve/tree/c0b901329435f3060a9b98720529ef1d5575ae69) |
| SASH | Llama 3.1 8B | [`4f4166729743`](https://github.com/sg-ai-safety-hub/zk-inference-prover/tree/4f41667297430a598165c4a8604258fe37d952ae) |
| zkvm-inference | GPT-2 | [`cc176ff8f9d0`](https://github.com/darshankabariya/zkvm-inference/tree/cc176ff8f9d024508f1849c0fd0a8cddcad2a100) |
| DeepProve | GPT-2 | [`f79de4324971`](https://github.com/Lagrange-Labs/deep-prove/tree/f79de4324971855517f98f1bad96be33ed87d058) |

<!-- /board -->

Every session has a record with its commands, timings, proof digests and verdicts, and every derived figure is recomputed from those records when the code changes (§12). How to run a prover again is in [docs/REPRODUCE.md](https://github.com/OpenLabAIVerification/inference-proofs/blob/main/docs/REPRODUCE.md). The figures in this paper are written from the site's data by `paper/build.py`.
