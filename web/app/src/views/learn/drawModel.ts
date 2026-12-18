/* What the drawing of one request shows for a step, as a view model: the parts lit, the brackets, the times under the
   parts, what a check alters and what the verifier answers, the reply's positions the proved copy picks apart, and the
   values the style sheet reads to lay it out (draw.ts). Pure. */

import { sig } from '../../lib/format';
import type { Vars } from '../../lib/vars';
import { breaks, type Place, placeWidth, rng, type Text } from './draw';
import { ALLP, CHECK_DRAW, type Ctx, type It, type Span, type Step } from './kinds';

/* what a check alters, and what the verifier answers */
export type Alt = 'model' | 'prompt' | 'reply';
export type Fx = {
  alt: Alt | null;
  strike: boolean;
  /* the caption over what is altered or taken away */
  caption: string | null;
  verdict: string | null;
  /* the line of the fidelity check: the prover's top-token agreement and the bar's */
  lead: string | null;
};

export type DrawView = {
  lit: readonly It[];
  /* the labels are off (the step names every part) */
  off: boolean;
  /* the counts under Prompt and Reply are printed */
  subs: boolean;
  /* the step's brackets: where each stands, null where it has none */
  brk: readonly [Span | null, Span | null];
  places: readonly Place[];
  ptag: string;
  fx: Fx | null;
  /* the fidelity figure's step and the check's dim the positions the copy picks apart */
  fid: boolean;
  /* the values the style sheet reads: the times' widths, the captions' lengths */
  vars: Vars;
  /* the effects over the drawing, as the style sheet names them */
  fxs: readonly string[];
};

function fxOf(st: Step, c: Ctx): Fx | null {
  const k = st.check;
  const d = k ? CHECK_DRAW[k] : undefined;
  if (!k || !d) return null;
  const state = c.s.checks.find((x) => x.id === k)?.state;
  const f = c.s.fidelity;
  const alt = d.alt ?? null;
  return {
    alt,
    strike: !!d.strike,
    caption: captionOf(alt, !!d.strike),
    verdict: (state && d.verdict[state]) || null,
    lead:
      k === 'fidelity' && f.percent != null
        ? `${sig(f.percent)} % top-token agreement${f.bar == null ? '' : `, the bar ${sig(f.bar)} %`}`
        : null,
  };
}

function captionOf(alt: Alt | null, strike: boolean): string | null {
  switch (alt) {
    case 'prompt':
      return '1 token altered';
    case 'reply':
      return '1 token altered at a time';
    case 'model':
      return '1 weight altered';
    default:
      return strike ? 'Removed' : null;
  }
}

/* the drawing for a step, or for the hub (st null: every part lit, no figure under it) */
export function drawView(st: Step | null, c: Ctx, places: readonly Place[], ptag: string): DrawView {
  const fx = st ? fxOf(st, c) : null;
  const v: Record<`--${string}`, string | number> = {};
  places.forEach((p, n) => {
    v[`--tw${n + 1}`] = `${placeWidth(p, false)}px`;
    v[`--tw${n + 1}-ph`] = `${placeWidth(p, true)}px`;
  });
  if (ptag) v['--nc-pt'] = ptag.length;
  if (fx?.caption) v['--nc-lb'] = fx.caption.length;
  if (fx?.verdict) v['--nc-vd'] = fx.verdict.length;
  if (fx?.lead) v['--nc-fd'] = fx.lead.length;
  const fxs = [
    ptag ? ['pt'] : [],
    fx?.caption ? ['lb'] : [],
    fx?.alt ? [`alt-${fx.alt}`] : [],
    fx?.strike ? ['strike'] : [],
    fx?.lead ? ['fd'] : [],
    fx?.verdict ? ['vd'] : [],
  ].flat();
  return {
    lit: st ? st.lit : ALLP,
    off: !!st && st.labels === false,
    subs: !st || !!st.subs,
    brk: [st?.brk[0] ?? null, st?.brk[1] ?? null],
    places,
    ptag,
    fx,
    fid: !!st?.fid || (st?.check === 'fidelity' && c.s.fidelity.percent != null),
    vars: v,
    fxs,
  };
}

/* the reply's positions where the proved copy picks another token: an even spread (the record keeps the share only) */
export function missed(NR: number, percent: number | null): ReadonlySet<number> {
  const miss = new Set<number>();
  if (percent == null) return miss;
  const m = NR - Math.round((NR * percent) / 100);
  for (let i = 0; i < NR; i++) if (Math.floor(((i + 1) * m) / NR) > Math.floor((i * m) / NR)) miss.add(i);
  return miss;
}

/* the token a check alters in the prompt, and the three it alters in turn in the reply */
const MARK_SEED = { prompt: 7, reply: 5 } as const;
type Altered = { prompt: number; reply: readonly number[] };
const altered = (NP: number, NR: number): Altered => ({
  prompt: Math.floor(NP * (0.3 + rng(MARK_SEED.prompt)() * 0.3)),
  reply: [0, Math.floor(NR * (0.35 + rng(MARK_SEED.reply)() * 0.3)), NR - 1],
});

/* the lines of a text arrive in reading order: a token's delay is its share of the text, in 40 steps */
const DELAYS = 40;

/* a token of a text: its place (its identity), its length, when it arrives, whether the copy picks it apart, whether
   it starts a line whatever the width, and its turn among the tokens a check alters (-1) */
export type Token = { id: number; len: number; delay: number; miss: boolean; br: boolean; alt: number };

export function tokens(t: Text, c: Ctx, fx: Fx | null, NP: number, NR: number): Token[] {
  const miss = t.id === 'reply' ? missed(NR, c.s.fidelity.percent) : new Set<number>();
  const alt = altered(NP, NR);
  return t.lens.map((len, i) => ({
    id: i,
    len,
    delay: Math.floor((i * DELAYS) / t.lens.length) / DELAYS,
    miss: miss.has(i),
    br: breaks(i),
    alt: altAt(fx, t.id, i, alt),
  }));
}

/* a token's mark where a check alters it: its turn among the altered (0 in the prompt), or -1 */
function altAt(fx: Fx | null, id: 'prompt' | 'reply', i: number, alt: Altered): number {
  if (fx?.alt !== id) return -1;
  if (id === 'prompt') return i === alt.prompt ? 0 : -1;
  return alt.reply.indexOf(i);
}
