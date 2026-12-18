/* Cost's two drawings, as places and words: cost in held GPU-seconds to scale (the one-time work, one tick a reply, one reply
   enlarged in its parts, STANDARD.md §4.2 #1 to #3, #7, #8), and tokens per second, proved and served (#10, #11). A
   place is a share of the drawing's width (0 to 1). */

import { val } from '../../card/model';
import type { Ctx } from './ctx';
import { count, nilWord, num, sig } from './figures';
import { logScale, logTicks, type Tick } from './scale';

/* ---------------- cost to scale ---------------- */
/* the one-time work to scale beside the replies after which it is a set share of the total: one tick a reply up to
   400 replies, a filled strip beyond */
export type OnceScale = {
  kind: 'scale';
  once: string;
  per: string;
  label: string;
  /* the one-time work's share of the width, and one reply's */
  w0: number;
  wr: number;
  /* the replies drawn as ticks (1 to n), or null for a filled strip */
  ticks: number[] | null;
};
/* one reply alone: the one-time work in words (its figure in GPU-seconds, or why there is none) */
export type OnceWords = { kind: 'reply'; once: { n: string } | { nil: string } };
export type Reply = {
  label: string;
  served: boolean;
  /* proving's share of the reply, and writing's after it */
  prov: number | null;
  gen: { x: number; w: number } | null;
};
export type OnceView = { top: OnceScale | OnceWords; reply: Reply };

function topOf(c: Ctx, per: number): OnceScale | OnceWords {
  const { s } = c;
  const once = val(s.once.seconds);
  const n = val(s.once.mark_replies);
  if (once && n) {
    const total = once + n * per;
    const w0 = total ? once / total : 0;
    return {
      kind: 'scale',
      once: num(once, 'gpus'),
      per: num(per, 'gpus'),
      label: `One-time work, ${num(once, 'gpus')} GPU-s, then ${count(n)} replies of ${num(per, 'gpus')} GPU-s each, to scale`,
      w0,
      wr: (1 - w0) / n,
      ticks: n <= 400 ? Array.from({ length: n }, (_, i) => i + 1) : null,
    };
  }
  if (once == null) return { kind: 'reply', once: { nil: nilWord(s.once.seconds) } };
  return { kind: 'reply', once: { n: once === 0 ? '0' : num(once, 'gpus') } };
}

export function onceView(c: Ctx): OnceView | null {
  const { s } = c;
  const per = val(s.total_s);
  if (per == null) return null;
  const served = val(s.rungRef.serving.seconds);
  const prov = val(s.proving_s);
  const gen = val(s.generation_s);
  const wp = prov != null ? prov / per : 0;
  const wg = gen != null ? gen / per : 0;
  const words = [
    served != null ? `served ${num(served, 'gpus')}, ` : '',
    prov != null ? `proving ${num(prov, 'gpus')}, ` : '',
    gen != null ? `generation ${num(gen, 'gpus')} ` : '',
  ].join('');
  return {
    top: topOf(c, per),
    reply: {
      label: `One reply: ${words}GPU-s, to scale`,
      served: served != null,
      prov: prov != null ? wp : null,
      gen: gen != null ? { x: wp, w: wg } : null,
    },
  };
}

/* ---------------- tokens per second, proved and served ---------------- */
/* a figure set on the decimal point it shares with the other: its whole part, flush right in a box as wide as the
   widest whole part (the others' whole parts, unseen, hold the width), and its decimals */
export type OnPoint = { whole: string; frac: string | null; room: { key: string; w: string }[] };
export type RateRow = {
  key: 'proved' | 'served';
  solid: boolean;
  fig: OnPoint | null;
  /* its mark's place, the gap between the two figures, and the drawing's name; null when either figure is missing */
  plot: { at: number; gap: [number, number]; label: string } | null;
};
export type TokensView = {
  scale: { ticks: Tick[] } | null;
  rows: RateRow[];
  /* the held unit the rates are per: the GPU, or 'instance' */
  on: string;
  unit: string;
  foot: string | null;
};
export function tokensView(c: Ctx): TokensView {
  const { s, d, gpu } = c;
  const r = s.rungRef;
  const p = val(s.tokens_per_s);
  const q = val(r.serving.tokens_per_s);
  const room = [
    { key: 'proved', v: p },
    { key: 'served', v: q },
  ].flatMap((x) => (x.v == null ? [] : [{ key: x.key, w: sig(x.v).split('.')[0] ?? '' }]));
  const sc = p != null && q != null ? logScale(Math.min(p, q), Math.max(p, q)) : null;
  const row = (key: RateRow['key'], v: number | null, solid: boolean): RateRow => {
    if (v == null) return { key, solid, fig: null, plot: null };
    const [whole = '', frac] = sig(v).split('.');
    return {
      key,
      solid,
      fig: { whole, frac: frac ? `.${frac}` : null, room },
      plot:
        sc && p != null && q != null
          ? { at: sc.at(v), gap: [sc.at(p), sc.at(q)], label: `${key}: ${sig(v)} tokens per second per ${gpu}` }
          : null,
    };
  };
  const cause = q == null && r.serving.cause ? `served: ${r.serving.cause}` : null;
  const note = d?.cost?.tokens_note ? 'Served ÷ proved tokens/s equals total cost vs. serving.' : null;
  return {
    scale: sc ? { ticks: logTicks(sc) } : null,
    rows: [row('proved', p, true), row('served', q, false)],
    on: gpu,
    unit: `tokens/s per ${gpu}`,
    foot: cause ?? note,
  };
}
