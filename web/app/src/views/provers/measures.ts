/* The measures of the axes: how each is read from a prover's record, printed, and laid on a scale. */

import { val } from '../../card/model';
import type { System } from '../../data/ip';
import { fmt, sig, whole } from '../../lib/format';
import type { YMeasure } from './def';

export type MeasureDef = {
  name: string;
  cap: string;
  get: (s: System) => number | null;
  fmt: (v: number) => string;
  tick: (t: number) => string;
  /* a linear scale (else a log scale) */
  lin: boolean;
};
export const MEAS: Record<YMeasure, MeasureDef> = {
  /* generating and proving one reply against serving it (STANDARD.md §4.2 #4) */
  total: {
    name: 'Cost vs serving',
    cap: 'Generating and proving cost vs. serving',
    get: (s) => val(s.total_x),
    fmt: (v) => fmt.x(v),
    tick: (t) => `${whole(t)}×`,
    lin: false,
  },
  /* the headline, the multiple a row is ranked by (STANDARD.md §4.2 #5, §9) */
  proving: {
    name: 'Proving vs serving',
    cap: 'Proving cost vs. serving',
    get: (s) => val(s.proving_x),
    fmt: (v) => fmt.x(v),
    tick: (t) => `${whole(t)}×`,
    lin: false,
  },
  proof: {
    name: 'Proof size',
    cap: 'Proof size per reply (MB)',
    get: (s) => {
      const b = val(s.proof_bytes);
      return b == null ? null : b / 1e6;
    },
    fmt: (v) => `${sig(v)} MB`,
    tick: (t) => `${whole(t)} MB`,
    lin: false,
  },
  verify: {
    name: 'Verify time',
    cap: 'Verification time per reply (s)',
    get: (s) => val(s.verify_s),
    fmt: (v) => fmt.s(v),
    tick: (t) => `${whole(t)} s`,
    lin: false,
  },
  fidelity: {
    name: 'Token match',
    cap: 'Reply tokens matching the original model (%)',
    get: (s) => s.fidelity.percent ?? null,
    fmt: (v) => fmt.pct(v),
    tick: (t) => `${whole(t)} %`,
    lin: true,
  },
};
export const SIZE_NAME = 'Model';

export type Tick = { at: number; t: string };
export type Scale = { pos: (v: number) => number; ticks: Tick[] };
/* a scale. The share of same tokens has one everywhere on the site: 60 % to 100 % (lower only when a value is under it).
   A log scale starts on a decade, so the foot of a plot has a value; across a panel it ends on one too. */
export function scaleOf(m: MeasureDef, vals: number[], across = false): Scale {
  if (!vals.length) return { pos: () => 0.5, ticks: [] };
  const mn = Math.min(...vals);
  const mx = Math.max(...vals);
  const ticks: Tick[] = [];
  if (m.lin) {
    const lo = Math.min(60, Math.floor(mn / 10) * 10);
    const hi = 100;
    for (let t = lo; t <= hi + 0.01; t += 10) ticks.push({ at: (t - lo) / (hi - lo), t: m.tick(t) });
    return { pos: (v) => (v - lo) / (hi - lo), ticks };
  }
  const lo = Math.floor(Math.log10(mn) + 1e-9);
  let hi = across ? Math.ceil(Math.log10(mx) - 1e-9) : Math.log10(mx) + 0.3;
  if (hi - lo < 1) hi = lo + 1;
  for (let e = lo; e <= Math.floor(hi + 1e-9); e++) ticks.push({ at: (e - lo) / (hi - lo), t: m.tick(10 ** e) });
  return { pos: (v) => (Math.log10(v) - lo) / (hi - lo), ticks };
}
