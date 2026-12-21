/* A prover's page prints a figure one way: four significant figures (lib/format.ts), a zero as 0, a count as a whole
   number, each quantity in the unit the card prints it in. Every figure is read from the board (ip.json) or the view
   (view.json); nothing here is a number of its own. */

import { val } from '../../card/model';
import type { Figure } from '../../data/ip';
import { sig as sig4 } from '../../lib/format';

export const sig = (v: number, n?: number): string => (Number(v) === 0 ? '0' : sig4(v, n));
export const count = (v: number): string => Math.round(Number(v)).toLocaleString('en-US');
export const plain = (v: number): string => String(Number(Number(v).toPrecision(3)));
export const short = (c: string | null | undefined, n = 7): string => String(c ?? '').slice(0, n);
export const plural = (n: number, one: string, many = `${one}s`): string => `${count(n)} ${n === 1 ? one : many}`;

/* the state of a check, in the page's words, and its ink */
const STATE: Readonly<Record<string, readonly [string, string]>> = {
  held: ['passed', 'green'],
  failed: ['failed', 'red'],
  undecided: ['not decided', 'hollow'],
};
export const stateOf = (state: string | undefined): readonly [string, string] =>
  STATE[state ?? 'undecided'] ?? ['not decided', 'hollow'];
/* a cause of a check, in the page's words */
export const CAUSE: Readonly<Record<string, string>> = { 'not run': 'not run yet' };
/* why a figure is absent */
const WHY: Readonly<Record<string, string>> = { missing_input: 'not measured', not_applicable: 'not applicable' };
export const nilWord = (o: Figure | null | undefined): string => (o?.reason && WHY[o.reason]) || 'not measured';

/* a quantity keeps the card's unit (GPU-s, MB, s); the table of each figure's record keeps the stored units */
export const UNIT = {
  x: { u: '×', f: (v: number) => v },
  gpus: { u: 'GPU-s', f: (v: number) => v },
  mb: { u: 'MB', f: (v: number) => v / 1e6 },
  s: { u: 's', f: (v: number) => v },
  pct: { u: '%', f: (v: number) => v },
  gb: { u: 'GB', f: (v: number) => (v * 1.048576) / 1000 },
  tok: { u: 'tokens/s', f: (v: number) => v },
  rate: { u: 'replies/GPU-s', f: (v: number) => v },
  tokens: { u: 'tokens', f: (v: number) => v },
  nats: { u: 'nats/token', f: (v: number) => v },
} as const;
export type Kind = keyof typeof UNIT;
export const num = (v: number, kind: Kind): string => sig(UNIT[kind].f(v));

/* two ends that print alike: how close they are, '0.001' for ends printed to three decimals, '1' for whole ends */
const under = (printed: string): string => {
  const dec = (printed.split('.')[1] ?? '').length;
  return dec ? `0.${'0'.repeat(dec - 1)}1` : '1';
};

/* n and range: "n = 3 · 40.69 to 41.11×". Two ends that print alike say how close they are; a measured zero has no
   range. */
export function span(o: Figure | null | undefined, kind: Kind, opts: { unit?: string; n?: boolean } = {}): string {
  if (!o || val(o) == null) return '';
  const u = opts.unit || UNIT[kind].u;
  const tail = u === '×' ? '×' : ` ${u}`;
  const bits: string[] = [];
  if (o.n != null && opts.n !== false) bits.push(`n = ${o.n}`);
  if (o.min != null && o.max != null && !(o.min === 0 && o.max === 0)) {
    const a = num(o.min, kind);
    const b = num(o.max, kind);
    bits.push(a === b ? `range under ${under(a)}${tail}` : `${a} to ${b}${tail}`);
  }
  return bits.join(' · ');
}

/* a figure of the view ({value, unit, n, stats}) in the unit the page prints that quantity in */
const VUNIT: Readonly<Record<string, readonly [string, number]>> = {
  ratio: ['×', 1],
  'gpu_s/request': ['GPU-s/reply', 1],
  gpu_s: ['GPU-s', 1],
  's/request': ['s/reply', 1],
  'B/request': ['MB/reply', 1e-6],
  'token/gpu_s': ['tokens/s per GPU', 1],
  'request/gpu_s': ['replies/GPU-s', 1],
  'cpu_s/request': ['CPU-s/reply', 1],
  count: ['replies', 1],
  token: ['tokens', 1],
  '%': ['%', 1],
  MiB: ['GB', 1.048576 / 1000],
  GiB: ['GiB', 1],
  'nat/token': ['nats/token', 1],
};
export type VFig = { num: string; unit: string; range: string; n: number | null | undefined };
export type VFigIn = {
  value?: number | null | undefined;
  unit?: string | null | undefined;
  n?: number | null | undefined;
  stats?: { min?: number | null | undefined; max?: number | null | undefined } | null | undefined;
};
/* the unit the page prints a stored unit in, and the factor it takes */
export const vunit = (unit: string | null | undefined): readonly [string, number] =>
  VUNIT[unit ?? ''] ?? [unit || '', 1];

export function vfig(f: VFigIn | null | undefined): VFig | null {
  if (!f || f.value == null) return null;
  const m = vunit(f.unit);
  const p = (v: number): string => (f.unit === 'count' || f.unit === 'token' ? count(v) : sig(v * m[1]));
  const lo = f.stats?.min;
  const hi = f.stats?.max;
  const ends = lo != null && hi != null ? [p(lo), p(hi)] : null;
  return {
    num: p(f.value),
    unit: m[0],
    range: ends && ends[0] !== ends[1] ? `${ends[0]} to ${ends[1]}` : '',
    n: f.n,
  };
}
