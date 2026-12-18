/* The card as the steps print it, as view models: on the last step one row a thing printed on the card, each with
   where it comes from; on a phone, what the step printed beside the card's small form. Pure. */
import { standing as cardStanding, reading, type World } from '../../card';
import {
  checkInk as cardCheckInk,
  gradeInk as cardGradeInk,
  causeOf,
  checkName,
  checkWords,
  val as cval,
  val,
} from '../../card/model';
import type { LearnWords } from '../../data/learn';
import { fmt, splitFig } from '../../lib/format';
import { cap } from '../../lib/text';
import { type Ctx, has } from './kinds';
import type { Rich } from './marks';
import { textOf } from './marks';
import type { Texts } from './text';

export type Source = { part: string; label: string; r: Rich; step: string };

/* the last step: one row a thing printed on the card, on one side. A row is named as the card names that thing, in
   its own case (the style sheet sets the names in capitals) */
export function sources(
  T: Texts,
  D: LearnWords,
  w: World,
  c: Ctx,
  side: 'front' | 'back',
  printed: readonly string[],
): Source[] {
  const { words, gtext } = T;
  const s = c.s;
  const gpus = (o: Parameters<typeof val>[0]): string => fmt.gpus(val(o) ?? 0);
  const passage = (k: keyof LearnWords['passages']): string => D.passages[k];
  const why = causeOf(c.sv.seconds, c.sv.cause);
  const rows: Source[] =
    side === 'back'
      ? [
          {
            part: 'proving',
            label: 'Proving',
            r: textOf(
              has(s.proving_s) && has(c.sv.seconds)
                ? `${gpus(s.proving_s)} proving ÷ ${gpus(c.sv.seconds)} serving`
                : 'Proving cost ÷ serving cost',
            ),
            step: 'proving',
          },
          {
            part: 'replies-per-proof',
            label: s.replies_per_proof === 1 ? 'Reply per proof' : 'Replies per proof',
            r: textOf('Number of replies covered by one proof'),
            step: 'proving',
          },
          { part: 'one-time', label: 'One-time work', r: words(gtext('One-time work'), 1), step: 'one-time-work' },
          {
            part: 'checks',
            label: `${s.checks.length} checks`,
            r: words(passage('binding'), [0]),
            step: 'run-check',
          },
          { part: 'standing', label: s.standing, r: words(passage('passed'), [2]), step: 'standing' },
        ]
      : [
          {
            part: 'standing',
            label: s.standing,
            /* a passed card prints no word for it: its filled field says it */
            r: textOf(
              s.passed ? `Shown by the filled field: ${cardStanding(w, s).detail}` : cap(cardStanding(w, s).detail),
            ),
            step: 'standing',
          },
          {
            part: 'total',
            label: 'Generating and proving',
            r: textOf(
              has(s.generation_s) && has(s.proving_s) && has(c.sv.seconds)
                ? `${gpus(s.generation_s)} generation + ${gpus(s.proving_s)} proving ÷ ${gpus(c.sv.seconds)} serving`
                : 'Generation + proving cost ÷ serving cost',
            ),
            step: 'writing',
          },
          {
            part: 'proof-size',
            label: 'Proof size',
            r: textOf('Average stored proof size per reply.'),
            step: 'proof-size',
          },
          {
            part: 'verify-time',
            label: 'Verify time',
            r: textOf('Average CPU time to verify one reply.'),
            step: 'checking',
          },
          {
            part: 'fidelity',
            label: 'Token match',
            r: textOf('Share of reply tokens matching the original model.'),
            step: 'fidelity',
          },
          {
            part: 'criteria',
            label: 'Criteria',
            r: textOf('Five security and fidelity properties graded from published docs and tests.'),
            step: 'criteria',
          },
          {
            part: 'model',
            label: c.model,
            r: textOf(
              has(c.sv.seconds)
                ? `Serving one reply costs ${gpus(c.sv.seconds)}`
                : `Serving one reply: not measured${why ? `, ${why}` : ''}`,
            ),
            step: 'models',
          },
        ];
  return rows.filter((r) => printed.includes(r.part));
}

/* what a step printed, beside the card's small form on a phone: the part's label and its figure, its state or grade
   (and whether the grade is our reading) */
export type Slot = {
  label: string;
  v:
    | { k: 'fig'; num: string; unit: string }
    | { k: 'none' }
    | { k: 'mark'; ink: string; text: string; reading: boolean };
};

export function slot(w: World, c: Ctx, part: string): Slot | null {
  const s = c.s;
  const fig = (label: string, text: string | null): Slot => {
    if (text == null) return { label, v: { k: 'none' } };
    const f = splitFig(text);
    return { label, v: { k: 'fig', num: f.num, unit: f.unit } };
  };
  const of = (x: number | null, f: (n: number) => string): string | null => (x == null ? null : f(x));
  if (part === 'one-time') return fig('One-time work', of(cval(s.once.seconds), fmt.gpus));
  if (part === 'proof-size') return fig('Proof size', of(cval(s.proof_bytes), fmt.mb));
  if (part === 'verify-time') return fig('Verify time', of(cval(s.verify_s), fmt.s));
  if (part === 'fidelity') return fig('Token match', of(s.fidelity.percent, fmt.pct));
  const ck = part.startsWith('check:') ? s.checks.find((x) => `check:${x.id}` === part) : undefined;
  if (ck)
    return {
      label: checkName(ck),
      v: { k: 'mark', ink: cardCheckInk(ck), text: checkWords(s)(ck)[1], reading: false },
    };
  const cr = part.startsWith('criterion:') ? s.criteria.find((x) => `criterion:${x.id}` === part) : undefined;
  if (cr)
    return {
      label: cr.name,
      v: { k: 'mark', ink: cardGradeInk(cr), text: cr.grade, reading: reading(w, s, cr.id) },
    };
  return null;
}
