Every system on the ladder faces the same request, passes through the same six checks, and is ranked by one cost figure. Here is how each step works in visual form; the full rules live on the [Checks](/checks) page.

## The request

:::figure request
Prompts are taken from public-domain books using a seed from a [public randomness beacon](https://docs.drand.love/) round published after the commit that fixed the [level](/mandate#level)'s constants, so nobody hand-picked them. At each step of generation, the model selects its single highest-scoring token. This is [[greedy decoding]], which gives each prompt one deterministic reply.
:::

## Commit, prove, verify

:::figure flow
The prover keeps the [[weights]]. The [[verifier]] receives only the [[commitment]], the prompt, the reply, and the proof. Keeping the weights off the verifier does not by itself guarantee they stay secret: SASH makes no weight-hiding claim, and FlashProve proves [[zero knowledge]] for its abstract protocol rather than for the C++ and CUDA programs we run ([Confidentiality](/checks#weights_hidden)). When a proof is accepted, it asserts that the reply is the greedy output of the committed copy of the model. That claim is [the statement](/statement).
:::

## Six checks

Every check runs the publisher's own prover honestly at its [[pinned commit]]. Three of the checks tamper with one input and check that the verifier rejects it. Because each tampered test starts from an honest prover run rather than an adversarial forgery attempt, passing them does not prove that forgery is impossible. That guarantee rests on the [[soundness]] bound the publisher states, which the [Integrity](/checks#unforgeable) petal grades.

:::figure checks
A system passes on a model when all six checks pass. A check that has not run yet, or whose run did not produce a countable result, stays not decided rather than passing or failing.
:::

## The figure

Within a model rung, the ladder ranks systems that passed and hold every required figure by a single number: **proving vs serving**. It divides what proving one more reply costs, once its tokens exist, by what serving the same reply without a proof costs. **Cost vs serving**, the whole proved reply with generation included, prints beside it.

:::measured fraction
Both sides are in GPU-seconds per reply on H200s, counted on the [[held hardware]] each one runs on. On the proving side, we count a [[further reply]]: the held time from the start of the `prove` call to the release of the session's last proof, less the work the prover's start does once, divided by its replies, less the time spent generating the reply's tokens. Work done once, such as committing to the weights or starting the prover, stands apart as [[one-time work]]. On the serving side, we run the model publisher's own release at full load. Systems on different models are never ranked against each other.
:::
