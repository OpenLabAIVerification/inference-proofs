/* What each step of Learn says (Body, lines.ts), read or computed from the board; figures through lib/format.ts.
   Pure: the same board and words give the same bodies. The steps of the cost are written in cost.ts, a check's step
   and a criterion's step in judge.ts. */
import { href, model as modelAddr } from '../../app/addr';
import type { Board } from '../../app/board';
import { standing as cardStanding, type World } from '../../card';
import { causeOf, shortModel } from '../../card/model';
import type { LearnWords } from '../../data/learn';
import { fmt } from '../../lib/format';
import { cap } from '../../lib/text';
import { costBodies, serveOf, type Words } from './cost';
import { checkBody, critBody, critFive, deepProver, type Judge } from './judge';
import type { Ctx, Step } from './kinds';
import {
  type Body,
  type Draft,
  empty,
  figure,
  hero,
  type Line,
  nil,
  type Other,
  type Para,
  post,
  pre,
  shown,
} from './lines';
import { plain, type Rich, textOf } from './marks';
import type { Steps } from './steps';
import type { Texts } from './text';

export type Model = {
  T: Texts;
  S: Steps;
  NP: number;
  NR: number;
  body(st: Step, c: Ctx): Body;
};

export function learnModel(b: Board, T: Texts, S: Steps, W: Words, w: World): Model {
  const { D } = W;
  const NP = b.ip.request.prompt_tokens;
  const NR = b.ip.request.output_tokens;
  const { words, gtext, art, page, clip, STATEMENT } = T;
  const copyPct = (c: Ctx, id: string): number | null => c.r.fidelity_copies.find((x) => x.id === id)?.percent ?? null;
  const passage = (k: keyof LearnWords['passages']): string => D.passages[k];
  const judge: Judge = { T, S, D, IP: b.ip, w, PW: W.PW };

  const BODIES: Readonly<Record<string, (c: Ctx) => Draft>> = {
    request: () => ({
      ...empty,
      call: [
        ...pre('Every prover receives the exact same request'),
        ...hero(`${NP} + ${NR}`),
        ...post(`tokens (${NP} prompt, ${NR} reply)`),
      ],
      terms: ['Prover', 'Token'],
      deep: [],
    }),
    serving: (c) => ({
      ...empty,
      call: figure(
        'Serving one reply costs',
        serveOf(c),
        '',
        'Baseline serving cost per reply',
        causeOf(c.sv.seconds, c.sv.cause),
      ),
      terms: ['Serving baseline'],
      mean: [textOf('Every cost multiple below is divided by this baseline cost.')],
      deep: [{ label: c.model, to: modelAddr(c.r.id) }],
    }),
    statement: (c) => ({
      ...empty,
      call: [...pre('An accepted proof shows'), { k: 'say', r: textOf(STATEMENT) }],
      terms: ['Commitment'],
      mean: [words(page('proof-of-inference')?.summary, [1])],
      deep: [
        {
          label: 'Article: What a proof shows',
          to: href(['learn', 'read', 'proof-of-inference'], { from: 'statement', prover: c.s.id }),
        },
        deepProver(c, 'statement', 'Statement'),
      ],
    }),
    ...costBodies({ S, W, NP, NR }),
    'proof-size': (c) => ({
      ...empty,
      call: figure('Proof size is', shown(c.s.proof_bytes, fmt.mb), 'per reply', 'Proof size per reply', ''),
      terms: ['Proof'],
      mean: [words(clip(D.figures['proof-size'] ?? '', ' ('))],
      deep: [deepProver(c, 'cost', 'Cost')],
    }),
    checking: (c) => ({
      ...empty,
      call: figure(
        'Verifying the proof takes',
        shown(c.s.verify_s, fmt.s),
        'per reply',
        'Verification time per reply',
        '',
      ),
      terms: ['Verifier'],
      mean: [art('how-a-check-works', 'The [[verifier]] receives only')],
      deep: [deepProver(c, 'cost', 'Cost')],
    }),
    fidelity: (c) => {
      const f = c.s.fidelity.percent;
      const deep = [deepProver(c, 'fidelity', 'Fidelity')];
      if (f == null)
        return {
          ...empty,
          call: [...pre('Fresh reply positions where the proved model matches the original'), ...nil],
          terms: ['Quantization'],
          deep,
        };
      const q8 = copyPct(c, 'q8_0');
      const q4 = copyPct(c, 'q4_k_m');
      const pair: Line[] = q8 != null && q4 != null ? [{ k: 'pair', q8: fmt.pct(q8), q4: fmt.pct(q4) }] : [];
      return {
        ...empty,
        call: [
          ...pre('The proved model matches the original token at'),
          ...hero(fmt.pct(f)),
          ...post('of fresh reply positions'),
          ...pair,
        ],
        terms: ['Quantization'],
        note: `Illustration only: ${NR - Math.round((NR * f) / 100)} of ${NR} tokens dimmed to show the match rate, not actual token positions.`,
        deep,
      };
    },
    standing: (c) => ({
      ...empty,
      call: [{ k: 'word', text: c.s.standing }, ...post(cap(cardStanding(w, c.s).detail))],
      mean: [words(passage('passed'), [2]), c.s.passed ? [] : words(D.undecided.lead, [0, 1])],
      deep: [deepProver(c, 'checks', 'Checks')],
    }),
    criteria: (c) => {
      const sub = words(passage('not_tested'), [1]);
      const call: Line[] = [{ k: 'say', r: words(passage('not_tested'), [0]) }];
      if (sub.length) call.push({ k: 'sub', r: sub });
      call.push({ k: 'five', rows: critFive(judge, c) });
      return {
        ...empty,
        call,
        mean: [words(gtext('Glyph'), [2])],
        deep: [deepProver(c, 'criteria', 'Criteria')],
      };
    },
    models: (c) => {
      const others: Other[] = b.rungs
        .filter((r) => r.id !== c.r.id)
        .map((r) => ({ id: r.id, name: shortModel(r.model), serve: shown(r.serving.seconds, fmt.gpus) }));
      const sv = serveOf(c);
      const lead: Line[] =
        sv == null
          ? [
              ...pre(`${c.name}’s multiples would be divided by the cost to serve one reply on ${c.model}`),
              ...nil,
              ...post(causeOf(c.sv.seconds, c.sv.cause)),
            ]
          : [...pre(`${c.name}’s multiples are all divided by`), ...hero(sv), ...post(`${c.model}’s serving cost`)];
      return {
        ...empty,
        call: [...lead, { k: 'others', models: others }],
        mean: [art('how-a-check-works', 'Systems on different models')],
        deep: [{ label: c.model, to: modelAddr(c.r.id) }],
      };
    },
  };
  function draft(st: Step, c: Ctx): Draft {
    if (st.check) return checkBody(judge, st.check, c);
    if (st.crit) return critBody(judge, st.crit, c);
    return BODIES[st.id]?.(c) ?? empty;
  }
  /* the terms as links to their entries, and the meanings, each a paragraph keyed by its text; an empty one is left out */
  function body(st: Step, c: Ctx): Body {
    const d = draft(st, c);
    const paras = (rs: readonly Rich[]): Para[] => rs.filter((r) => r.length).map((r) => ({ key: plain(r), r }));
    return { ...d, terms: paras(d.terms.map((t) => T.term(t))), mean: paras(d.mean) };
  }
  return { T, S, NP, NR, body };
}
