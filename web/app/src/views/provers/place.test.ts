/* The names on the axes, placed as a pure function of the plots' geometry: on the board, and on a crowded board (a
   model with many provers, values close together). What holds whatever the geometry: no two names overlap, a name lies
   inside its plot (with the small margins the placing allows) or comes with the pointer, the same input places the same
   way, and a name moved off its mark has a line leading to it. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { world } from '../../card';
import type { IP } from '../../data/ip';
import { parse } from '../../data/load';
import type { Measure, YMeasure } from './def';
import { firstFrame, firstSizes } from './first';
import { type Placed, place, type Sizes } from './place';
import { column, type Frame, frameOf, scales } from './plots';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const ip: IP = parse('ip', readFileSync(path.join(dir, 'ip.json'), 'utf8'));

/* the board with `n` provers on its first model, their values spread over two decades, some close together */
function crowded(n: number): IP {
  const r0 = ip.rungs[0];
  const s0 = r0?.systems[0];
  const { total_x: tx, proving_x: px, proof_bytes: pb } = s0 ?? {};
  if (!r0 || !s0 || !tx || !px || !pb) throw new Error('the board has no prover with figures to copy');

  const systems = Array.from({ length: n }, (_, i) => ({
    ...s0,
    id: `p${i}`,
    name: `Prover ${i}`,
    position: i + 1,
    passed: i % 3 !== 0,
    /* the ranked measure, rising with the position */
    total_x: { ...tx, v: 10 * 1.18 ** i + (i % 4 === 0 ? 0 : 0.2 * i) },
    proving_x: { ...px, v: 5 * 1.15 ** i },
    verify_s: { ...px, unit: 's/request', v: 2 + ((i * 7) % 11) },
    proof_bytes: { ...pb, v: 1e6 * (1 + ((i * 5) % 9)) },
  }));
  return { ...ip, rungs: [{ ...r0, systems }, ...ip.rungs.slice(1)] };
}

type Case = { name: string; ip: IP; x: Measure; y: YMeasure; plane: number; innerHeight: number };
const CASES: Case[] = [];
for (const [name, b] of [
  ['the board', ip],
  ['six provers', crowded(6)],
  ['twenty provers', crowded(20)],
] as const)
  for (const [x, y] of [
    ['size', 'total'],
    ['verify', 'total'],
    ['size', 'proving'],
    ['proof', 'verify'],
  ] as const)
    for (const [plane, innerHeight] of [
      [1344, 900],
      [960, 700],
      [1900, 1200],
    ] as const)
      CASES.push({ name: `${name}, ${y} by ${x}, ${plane} by ${innerHeight}`, ip: b, x, y, plane, innerHeight });

function lay(c: Case): { f: Frame; placed: Placed[]; sizes: Sizes; facet: boolean } {
  const B = board(c.ip);
  const w = world({ ip: c.ip });
  const sc = scales(B, c.x, c.y);
  const n = B.rungs.length;
  const W = (c.plane - (n - 1) * 24) / n;
  const f = frameOf(B, c.x, c.y, {
    phone: false,
    plane: c.plane,
    innerHeight: c.innerHeight,
    label: 40,
    W: B.rungs.map(() => W),
    rem: 1,
  });
  const cols = B.rungs.map((r, i) => column(B, w, r, i, f, sc));
  const facet = sc.mX != null;
  const sizes = firstSizes(cols, facet);
  return { f, placed: cols.map((col) => place(col, f, sizes, facet)), sizes, facet };
}

describe('the names on the axes', () => {
  for (const c of CASES)
    it(c.name, () => {
      const { f, placed, sizes, facet } = lay(c);
      for (const [i, pl] of placed.entries()) {
        const W = f.W[i] ?? 0;
        const boxes = Object.entries(pl.marks)
          .filter(([, s]) => !s.bare)
          .map(([k, s]) => {
            const z = sizes[k] ?? { w: 0, h: 0 };
            return { k, x: s.left + s.tx, y: s.top + s.ty, w: z.w, h: z.h };
          });
        /* inside the plot, within the margins the placing allows */
        for (const b of boxes) {
          expect(b.x + b.w, b.k).toBeLessThanOrEqual(W + 12);
          expect(b.y, b.k).toBeGreaterThanOrEqual(-10.05);
          expect(b.y + b.h, b.k).toBeLessThanOrEqual(f.Hh + 10.05);
          if (facet) expect(b.x, b.k).toBeGreaterThanOrEqual(f.G - 2);
        }
        /* no two names on each other */
        for (const [j, a] of boxes.entries())
          for (const b of boxes.slice(j + 1)) {
            const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
            expect(apart, `${a.k} and ${b.k}`).toBe(true);
          }
        /* a name moved off its mark has a line to it */
        for (const [k, s] of Object.entries(pl.marks)) {
          const h = sizes[k]?.h ?? 0;
          const off = facet ? s.ty !== -h / 2 && !s.bare : Math.abs(s.ty + h / 2) > 5;
          if (off) expect(pl.lines.some((l) => l.key === `ld ${k}`)).toBe(true);
        }
      }
      expect(lay(c).placed).toEqual(placed);
    });

  it('by model, the line of the marks moves left only as far as the longest name needs', () => {
    const B = board(ip);
    const w = world({ ip });
    const sc = scales(B, 'size', 'proving');
    const f = firstFrame(B, { x: 'size', y: 'proving' }, sc);
    const cols = B.rungs.map((r, i) => column(B, w, r, i, f, sc));
    const col = cols[0];
    const key = col?.marks[0]?.key ?? '';
    if (!col) throw new Error('no column');
    const wide = place(col, f, { [key]: { w: 120, h: 63 } }, false);
    const long = place(col, f, { [key]: { w: 400, h: 63 } }, false);
    expect(wide.lineX).toBe(col.lineX);
    expect(long.lineX).toBe(Math.max(f.G + 14, Math.floor(col.W - 16 - 400)));
  });
});

describe('the value beside a small card, by model', () => {
  it('is set by the width of its own plot, not by the last plot', () => {
    const b = crowded(6);
    const B = board(b);
    const w = world({ ip: b });
    const sc = scales(B, 'size', 'proving');
    const f = firstFrame(B, { x: 'size', y: 'proving' }, sc);
    /* every plot 600 px wide, then the first narrowed under 452 px and the others as they were */
    const cols = B.rungs.map((r, i) => ({ ...column(B, w, r, i, f, sc), W: 600 }));
    const ones = cols[0]?.marks.filter((m) => m.kind === 'one') ?? [];
    if (!ones.length || cols.length < 2) throw new Error('the first plot has no prover of its own');
    const wide = firstSizes(cols, false);
    const narrow = firstSizes(
      cols.map((c, i) => (i === 0 ? { ...c, W: 440 } : c)),
      false,
    );
    for (const m of ones) expect(narrow[m.key]?.w ?? 0, m.key).toBeLessThan(wide[m.key]?.w ?? 0);
    for (const c of cols.slice(1)) for (const m of c.marks) expect(narrow[m.key], m.key).toEqual(wide[m.key]);
  });
});
