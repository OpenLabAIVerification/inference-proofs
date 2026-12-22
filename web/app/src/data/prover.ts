/* data/prover.json: a prover's page's own sentences, written by the harness (iproofs.site.cards `provers`), by
   system id. Sentences only: where one needs a figure it holds a slot ({batch}, {tolerance}) the page fills from the
   record. Text fields hold the site's markup (a quote is <a data-c="qt">).

   Below it, what a prover's page reads of data/view.json beside what the card reads: data/view.ts spreads these shapes
   into its own (a row of a rung, a rung, the view, a system). */
import { z } from 'zod/mini';
import { Missing } from './ip';

const str = z.string();
const num = z.number();
/* a field the page guards against: absent or null */
const opt = <T extends z.ZodMiniType>(t: T) => z.optional(z.nullable(t));

/* ---------------- data/prover.json ---------------- */
const CriterionWords = z.object({
  id: str,
  /* the record the sentences were written for: printed only when the board's record is that one */
  for_step: opt(str),
  for_grade: str,
  sentence: str,
  kv: z.array(z.object({ k: str, v: str })),
  /* one list a step of the track (Partly met, Mostly met, Met), one sentence a missing item */
  steps: z.array(z.array(str)),
  extra: str,
  evidence: str,
  evidence_label: str,
  why: str,
});
export type CriterionWords = z.infer<typeof CriterionWords>;

export const PageWords = z.object({
  criteria: z.optional(z.object({ rows: z.array(CriterionWords), foot: opt(z.object({ html: str })) })),
  checks: z.optional(z.object({ kept: z.record(str, z.object({ what: str, note: z.optional(str) })) })),
  cost: z.optional(
    z.object({
      tiles: z.array(z.object({ k: str, note: str })),
      served_note: str,
      routes: str,
      parts_note: str,
      tokens_note: str,
      summary: str,
      generation: str,
    }),
  ),
  fidelity: z.optional(z.object({ tiles: z.array(z.object({ k: str, notes: z.array(str) })), summary: str })),
});
export type PageWords = z.infer<typeof PageWords>;

export const ProverWords = z.record(z.string(), PageWords);
export type ProverWords = z.infer<typeof ProverWords>;

/* ---------------- what a prover's page reads of data/view.json ---------------- */
const Quote = z.object({ text: str, url: str });
/* AGENTS.md rule 9, STANDARD.md §4.4: a value read from the publisher's words, not said in one sentence: what we read
   and the quotes it rests on */
const ReadAs = z.object({ what: str, quotes: z.array(z.object({ text: str, source: str })) });
const Stats = z.object({ min: opt(num), max: opt(num) });

/* a figure of the view ({value, unit, n, stats} with its labels and its record, STANDARD.md §12) */
export const viewFigure = {
  unit: opt(str),
  n: opt(num),
  stats: opt(Stats),
  grade: opt(str),
  source: opt(str),
};
const Figure = z.object({ value: opt(num), null_reason: opt(str), scope: opt(str), ...viewFigure });
export type ViewFigure = z.infer<typeof Figure>;

/* a criterion's record (glyph): what is missing for each step, the facts a sentence names, what the evidence holds */
export const viewGlyph = {
  step: opt(str),
  to_met: opt(
    z.array(
      z.object({
        /* null: what decides a criterion that is not decided */
        to: opt(str),
        items: z.array(
          z.object({
            need: opt(str),
            by: opt(str),
            k: opt(num),
            floor: opt(num),
            terms: opt(z.array(num)),
          }),
        ),
      }),
    ),
  ),
  facts: opt(
    z.object({
      expression: opt(str),
      upper: opt(z.object({ value: num, shown: opt(z.boolean()) })),
      green: opt(z.object({ value: num, shown: opt(z.boolean()) })),
      /* Fidelity (STANDARD.md §8.4): the row's and each control's mean top-token agreement, in percent, over n replies */
      mean: opt(num),
      n: opt(num),
      controls: opt(z.record(z.string(), z.object({ mean: num }))),
      /* Integrity (§8.2): the stated bound, what it covers and how it is known */
      terms: opt(z.array(num)),
      basis: opt(z.enum(['proved', 'conjectured', 'not_said'])),
      adversary: opt(z.enum(['any_prover', 'weaker', 'not_said'])),
      program: opt(z.enum(['proved', 'stated', 'not_stated'])),
      batch: opt(z.enum(['each_member', 'together', 'not_said'])),
      batch_size: opt(num),
      one_reply: opt(z.boolean()),
      conditions_shown: opt(z.boolean()),
      /* the bits Met needs, a fixed term held to its own limit (STANDARD.md §8.2) */
      strong: opt(z.boolean()),
      /* Confidentiality (§8.3): whether the publisher says the weights stay hidden, how it is known, what is visible */
      stated: opt(z.union([z.boolean(), z.literal('not_stated')])),
      verifier_gets_weights: opt(z.union([z.boolean(), z.literal('not_said')])),
      proof: opt(z.enum(['none', 'protocol', 'configuration_run'])),
      programs: opt(z.enum(['stated', 'expected', 'not_stated'])),
      listed: opt(z.boolean()),
      fitted: opt(z.array(str)),
      visible_count: opt(num),
      at_least: opt(z.boolean()),
      /* Trust assumptions (§8.6) */
      rests_on: opt(str),
      publicly_checkable: opt(z.union([z.boolean(), z.literal('not_said')])),
      clause: opt(str),
    }),
  ),
  /* Formally verified (§8.5): how far the machine-checked proof reaches, and our build of it */
  formal: opt(
    z.object({
      reach: str,
      conclusion: opt(str),
      tool: opt(str),
      input_code_unverified: opt(z.boolean()),
      build: opt(z.object({ status: opt(str) })),
    }),
  ),
  quotes: opt(z.array(z.unknown())),
  forms: opt(z.array(z.unknown())),
  visible: opt(z.array(z.object({ tag: str }))),
  visible_at_least: opt(z.boolean()),
  read_facts: opt(z.array(z.unknown())),
  sources: opt(z.array(z.unknown())),
};

/* the row's FIDELITY test against the bar on its replies' top-token agreement (STANDARD.md §7.3) */
export const viewRowFidelity = { n: opt(num), p_above_bar: opt(num) };
/* a KL figure held as an object */
export const viewKl = { value: opt(num), ...viewFigure };

const Said = z.object({ id: str, said: opt(z.array(Quote)) });
const Kept = z.object({ run_id: opt(str), slot: opt(num), cause: opt(str) });

export const viewRow = {
  honest_accepted: opt(num),
  record: opt(str),
  /* the profile the row ran on (STANDARD.md §4.6) */
  profile: opt(str),
  /* each counted session's own figures (§5.1) */
  sessions: opt(
    z.array(
      z.object({
        slot: opt(num),
        run_id: opt(str),
        units: opt(num),
        held_seconds_per_reply: opt(num),
        cause: opt(str),
      }),
    ),
  ),
  /* §4.1: each required figure the row lacks */
  incomplete: opt(z.array(Missing)),
  /* §11.4: each figure a record made before STANDARD.md captured by an older method, with the note naming the
     difference and the runs that show it */
  capture: opt(z.array(z.object({ figures: z.array(num), note: str, runs: z.array(str) }))),
  /* §4.2 #14: the verifier inputs given once per model or commitment, outside proof size, bytes per session */
  verifier_inputs: opt(z.array(z.object({ name: str, bytes: z.array(num) }))),
  incomplete_sessions: opt(z.array(Kept)),
  /* §5.1: sessions at another prover identity, listed and never counted */
  archived_sessions: opt(z.array(Kept)),
  security: opt(z.object({ words: str, source: opt(str), read_as: opt(ReadAs) })),
  statement: opt(
    z.object({
      program: opt(str),
      card: opt(str),
      rows: opt(z.array(Said)),
      verifier_files: opt(z.array(str)),
      prompt_tokens: opt(num),
      output_tokens: opt(num),
      reply: opt(str),
      proof_files: opt(num),
      proof_caveat: opt(str),
      architecture_visible: opt(str),
      untimed: opt(z.array(str)),
      proof_parts: opt(z.array(z.object({ kind: str, count: num }))),
    }),
  ),
  checks: opt(
    z.array(
      z.object({
        id: str,
        evidence: opt(z.array(str)),
        trials: opt(
          z.array(
            z.object({
              control: str,
              position: opt(str),
              trials: num,
              inputs: opt(num),
              no_proof: opt(num),
              refused: opt(num),
            }),
          ),
        ),
      }),
    ),
  ),
  trials_kept: opt(
    z.array(
      z.object({
        id: str,
        place: str,
        record: str,
        honest: num,
        accepted: num,
        counted: opt(num),
        changed: num,
        changed_rejected: num,
      }),
    ),
  ),
  /* §4.2 #12: device use during prove */
  device: opt(
    z.object({
      gpu_util_mean: opt(Figure),
      gpu_memory_peak: opt(Figure),
      cpu_seconds_per_reply: opt(Figure),
      cpus_busy_mean: opt(Figure),
      host_memory_peak: opt(Figure),
      cpu_model: opt(str),
    }),
  ),
  /* §7.5: the KL the system's own code gives, a detail printed only where measured */
  kl: opt(z.object({ value: opt(num), unit: opt(str), n: opt(num), note: opt(str), source: opt(str) })),
  /* §4.8, §7.2: the row's matched leading tokens, a detail */
  matched_leading_tokens: opt(z.object({ n: num, mean_prefix: num })),
  /* §3.1, §4.8: for a system whose reply writer ends a reply at the model's end tokens, the replies that ended early
     and the reply tokens proved; absent for any other */
  ended_early: opt(z.object({ end_tokens: z.array(num), replies: opt(Figure), tokens_proved: opt(Figure) })),
  machine: opt(
    z.object({
      sessions: opt(num),
      gpus_visible: opt(z.array(num)),
      gpus_bound: opt(z.array(num)),
      verifier_cpus: opt(z.array(num)),
      cpu_model: opt(z.array(str)),
      /* §6.4: where the verdicts were reached, from each session's re-verify */
      verify_records: opt(z.array(str)),
      verifier_cpu_model: opt(z.array(str)),
      verifier_provider: opt(z.array(str)),
      verifier_host: opt(z.array(str)),
      verify_gpu_visible: opt(z.array(z.boolean())),
      provider: opt(z.array(str)),
      image: opt(z.array(str)),
      harness_commit: opt(z.array(str)),
      adapter_commit: opt(z.array(str)),
    }),
  ),
  /* §4.3: where the generation part comes from */
  split: opt(
    z.object({
      source: opt(z.enum(['marks', 'adapter'])),
      phase: opt(str),
      sessions: opt(z.array(z.object({ phases_seconds: num, prove_call_seconds: num }))),
      tolerance: opt(num),
    }),
  ),
  /* §4.3: the fixed work of the prover's start the adapter reports, moved from c to F */
  fixed: opt(
    z.object({
      source: opt(z.enum(['adapter'])),
      phases: opt(z.array(str)),
      sessions: opt(z.array(z.object({ phases_seconds: num, prove_call_seconds: num }))),
      cause: opt(str),
      tolerance: opt(num),
    }),
  ),
  /* §5.1: the replies the counted sessions were asked for and those the verifier accepted, a session each, and each
     proof not accepted with the verifier's exit code and last line; a reply not accepted counts in no figure */
  replies: opt(
    z.object({
      asked: num,
      accepted: num,
      sessions: z.array(z.object({ slot: opt(num), asked: num, accepted: num })),
      not_accepted: z.array(z.object({ slot: opt(num), request_index: num, exit_code: opt(num), last_line: opt(str) })),
    }),
  ),
  precision: opt(
    z.object({
      record: str,
      proved: str,
      /* absent where the workload record states no width for the proved weights */
      proved_words: opt(str),
      bits: opt(num),
      bits_covers: opt(str),
      bits_source: opt(str),
      /* stated by the publisher, or computed from the format it states or the workload's files (§4.2 #20) */
      bits_basis: opt(z.enum(['stated', 'computed'])),
      /* AGENTS.md rule 9: the stated width rests on our reading of these quotes */
      bits_read_as: opt(ReadAs),
      /* §4.2 #20: the publisher is silent on the proved precision */
      not_stated: opt(z.boolean()),
      number_format: opt(
        z.object({
          weights: z.object({ value: str, quotes: z.array(Quote) }),
          activations: z.object({ value: str, quotes: z.array(Quote) }),
        }),
      ),
    }),
  ),
};

/* a control's KL against the original */
const KlFig = z.object({ value: opt(num) });
/* §7.4: a set's top-token agreement at fresh positions at the rung's reference, its details (§4.8: the loop share, the
   agreement over all positions), or why it has none */
const TtFigure = z.object({
  percent: opt(num),
  percent_interval: opt(z.array(num)),
  n: opt(num),
  loop_percent: opt(num),
  all_percent: opt(num),
  cause: opt(str),
});
export type TtFigure = z.infer<typeof TtFigure>;

export const viewRung = {
  publisher: opt(str),
  requests_per_session: opt(num),
  baseline: opt(
    z.object({
      release: opt(z.object({ publisher: str, precision: str })),
      profile: opt(str),
      gpus: opt(num),
      gpu: opt(str),
      concurrency: opt(num),
      run_id: opt(str),
    }),
  ),
  fidelity: opt(
    z.object({
      bar: opt(z.object({ control: str, percent: num })),
      controls: opt(z.array(z.object({ id: str, kind: str, mean_prefix: opt(num), kl: opt(KlFig) }))),
      runs: opt(z.array(z.object({ engine: str, part: opt(str), slots: opt(num) }))),
    }),
  ),
  top_token: opt(
    z.object({
      rows: opt(z.record(str, TtFigure)),
      controls: opt(z.array(z.extend(TtFigure, { id: str, kind: str }))),
      reference: opt(TtFigure),
      positions: opt(num),
      ngram: opt(num),
      label: opt(str),
      path: opt(str),
      records: opt(z.array(str)),
      record: opt(str),
    }),
  ),
  original: opt(z.object({ repo: str, revision: str, dtype: opt(str), publisher_repo: opt(str) })),
};

export const viewSystem = {
  paper: opt(str),
};
/* the pin of a system run at a pull request: where it is, and what its upstream did */
export const viewPin = { url: opt(str), upstream_commit: opt(str), upstream_outcome: opt(str), record: opt(str) };

export const viewTop = {
  constants: opt(
    z.object({
      timed_batches: opt(num),
      plateau: opt(num),
      one_time_share: opt(num),
      fidelity_exact_up_to: opt(num),
      fidelity_resamples: opt(num),
    }),
  ),
  engine: opt(z.object({ name: str, version: str })),
  release: opt(z.object({ id: str, standard: opt(str) })),
  corpus: opt(z.object({ texts: num, hosts: opt(z.array(str)), licences: opt(z.array(str)) })),
};
