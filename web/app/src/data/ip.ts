/* data/ip.json: the view reduced to what a card prints (iproofs.site.cards `summary`). Every figure is a value the
   board stores, copied with its unit, n and range, or null with the board's reason. Nothing here is computed. */
import { z } from 'zod/mini';

/* a board figure as a card holds it (app.py `fig`): a value, or none with the board's reason, as stored (`reason`,
   its null_reason: missing_input, not_applicable...) and in the site's words for it (`why`, "a number it is calculated
   from is missing"), which a card prints as the cause */
export const Figure = z
  .object({
    v: z.nullable(z.number()),
    unit: z.nullable(z.string()),
    n: z.nullable(z.number()),
    min: z.nullable(z.number()),
    max: z.nullable(z.number()),
    reason: z.optional(z.string()),
    why: z.optional(z.string()),
  })
  .check(
    z.refine((f) => (f.v === null) === (f.reason !== undefined && f.why !== undefined), {
      message: 'a figure holds a value, or none with its reason and the words for it',
    }),
  );
export type Figure = z.infer<typeof Figure>;
const Fig = z.nullable(Figure);

export const Check = z.object({
  id: z.string(),
  name: z.string(),
  /* iproofs.checks: HELD, FAILED, UNDECIDED */
  state: z.enum(['held', 'failed', 'undecided']),
  cause: z.nullable(z.string()),
  note: z.nullable(z.string()),
});
export type Check = z.infer<typeof Check>;

export const Criterion = z.object({
  id: z.string(),
  name: z.string(),
  ask: z.string(),
  /* iproofs.glyph: GREEN, AMBER, RED, HOLLOW */
  ink: z.enum(['green', 'amber', 'red', 'hollow']),
  /* null: the criterion is not decided (ink hollow) */
  step: z.nullable(z.string()),
  grade: z.string(),
  reason: z.nullable(z.string()),
});
export type Criterion = z.infer<typeof Criterion>;

/* a counted session's own figures (§5.1): held units, held GPU-seconds a reply, its total multiple, its one-time
   work */
const Session = z.object({
  slot: z.nullable(z.number()),
  run_id: z.nullable(z.string()),
  units: z.nullable(z.number()),
  held_s_per_reply: z.nullable(z.number()),
  generation_s_per_reply: z.nullable(z.number()),
  total_x: z.nullable(z.number()),
  one_time_s: z.nullable(z.number()),
});

/* a required figure of §4.2 the row lacks (§4.1): its number, its name and why */
export const Missing = z.object({ figure: z.number(), name: z.string(), reason: z.string() });
export type Missing = z.infer<typeof Missing>;

export /* another version of a prover: its id is its page's */
const Version = z.object({ id: z.string(), name: z.string() });

const System = z.object({
  id: z.string(),
  name: z.string(),
  rung: z.string(),
  repo: z.nullable(z.string()),
  commit: z.string(),
  configuration: z.string(),
  passed: z.boolean(),
  position: z.nullable(z.number()),
  standing: z.string(),
  incomplete: z.array(Missing),
  /* §9: the current version of this prover, on an earlier version kept on the board (it holds no position), else null;
     and the earlier versions kept beside this one */
  newer: z.nullable(Version),
  older: z.array(Version),
  checks: z.array(Check),
  checks_not_held: z.array(z.string()),
  criteria: z.array(Criterion),
  /* §4.2 #1 to #5: held GPU-seconds a reply, its two parts, the two multiples */
  total_s: Fig,
  generation_s: Fig,
  proving_s: Fig,
  total_x: Fig,
  proving_x: Fig,
  tokens_per_s: Fig,
  verify_s: Fig,
  proof_bytes: Fig,
  profile: z.string(),
  replies_per_proof: z.nullable(z.number()),
  once: z.object({
    seconds: Fig,
    mark_replies: Fig,
    setups: z.array(
      z.object({
        id: z.string(),
        record: z.string(),
        profile: z.string(),
        seconds: z.number(),
      }),
    ),
  }),
  /* §4.2 #12: device use during prove */
  device: z.object({
    gpu_util_pct: Fig,
    gpu_memory_mib: Fig,
    cpu_s_per_reply: Fig,
    cpus_busy: Fig,
    host_memory_gib: Fig,
    cpu_model: z.nullable(z.string()),
  }),
  fidelity: z.object({
    percent: z.nullable(z.number()),
    interval: z.nullable(z.array(z.number())),
    n: z.nullable(z.number()),
    /* the bar of the Fidelity check, the damaged copy's top-token agreement (STANDARD.md §7.3) */
    bar: z.nullable(z.number()),
  }),
  proved_copy: z.object({
    id: z.nullable(z.string()),
    words: z.nullable(z.string()),
    bits: z.nullable(z.number()),
    scope: z.nullable(z.string()),
  }),
  /* §4.2 #19: the publisher's words on soundness at the pin, with their source */
  security: z.nullable(z.object({ words: z.string(), source: z.nullable(z.string()) })),
  sessions: z.array(Session),
  /* each a list: one value a distinct machine of the row's sessions */
  machine: z.object({
    gpu_model: z.nullable(z.array(z.string())),
    gpus_bound: z.nullable(z.array(z.number())),
    cpu_model: z.nullable(z.array(z.string())),
    verifier_cpus: z.nullable(z.array(z.number())),
    provider: z.nullable(z.array(z.string())),
  }),
});
export type System = z.infer<typeof System>;

export const Rung = z.object({
  id: z.string(),
  model: z.string(),
  publisher: z.string(),
  parameters_total: z.number(),
  parameters_active: z.number(),
  replies_per_session: z.number(),
  /* §4.2 #9, #11: serving one reply at full load, in held GPU-seconds, and the rate */
  serving: z.object({
    seconds: Fig,
    tokens_per_s: Fig,
    profile: z.nullable(z.string()),
    gpu_model: z.nullable(z.string()),
    gpus: z.nullable(z.number()),
    concurrency: z.nullable(z.number()),
    cause: z.nullable(z.string()),
    /* null: the step failed (its warning is in the run's record), §4.5 */
    ladder: z.array(z.object({ concurrency: z.number(), replies_per_gpu_s: z.nullable(z.number()) })),
  }),
  fidelity_copies: z.array(z.object({ id: z.string(), kind: z.string(), percent: z.nullable(z.number()) })),
  systems: z.array(System),
});
export type Rung = z.infer<typeof Rung>;

export const NotRun = z.object({ id: z.string(), name: z.string(), reason: z.string() });
export type NotRun = z.infer<typeof NotRun>;

export const IP = z.object({
  release: z.object({
    id: z.string(),
    date: z.string(),
    board: z.string(),
    standard: z.string(),
    level_digest: z.string(),
  }),
  request: z.object({ prompt_tokens: z.number(), output_tokens: z.number(), decoding: z.string() }),
  level: z.string(),
  check_names: z.record(z.string(), z.string()),
  criteria_names: z.record(z.string(), z.string()),
  criteria_asks: z.record(z.string(), z.string()),
  grades: z.array(z.string()),
  rungs: z.array(Rung),
  not_run: z.array(NotRun),
});
export type IP = z.infer<typeof IP>;
