/* The Provers views' reading of the board: the form of a hand at each count of cards a row holds, the card the pointer
   draws out of a filed hand, the ledger of side by side, a model's figures. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { parse } from '../../data/load';
import { figures } from './figures';
import { famOf, formOf, handOf, handVars, raisedAt } from './model';
import { ledgerRows } from './rows';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const ip = parse('ip', readFileSync(path.join(dir, 'ip.json'), 'utf8'));
const B = board(ip);

describe('a hand on the table', () => {
  it('is flat up to two rows, its two rows even', () => {
    expect(formOf(3, 4, false)).toEqual({ kind: 'flat', across: 0 });
    expect(formOf(5, 4, false)).toEqual({ kind: 'flat', across: 3 });
    expect(formOf(8, 4, false)).toEqual({ kind: 'flat', across: 4 });
  });
  it('is stacked past two rows: the cards a row holds less one, then a pile of the others', () => {
    expect(formOf(9, 4, false)).toEqual({ kind: 'stacked', shown: 3, more: 6 });
    expect(formOf(3, 1, false)).toEqual({ kind: 'stacked', shown: 1, more: 2 });
  });
  it('is filed when open: columns of strips, as many rows as a row of cards needs', () => {
    expect(formOf(9, 4, true)).toEqual({ kind: 'filed', rows: 3, cols: 3 });
    expect(formOf(13, 5, true)).toEqual({ kind: 'filed', rows: 3, cols: 5 });
  });
  it('carries its form at each count, and the cards whole at the foot of a column', () => {
    const r0 = ip.rungs[0];
    const s0 = r0?.systems[0];
    if (!r0 || !s0) throw new Error('no prover');
    const systems = Array.from({ length: 7 }, (_, i) => ({ ...s0, id: `p${i}` }));
    const big = { ...ip, rungs: [{ ...r0, systems }] };
    const h = handOf(board(big), big.rungs[0] ?? r0, 'board', true);
    /* open with 7 cards: filed at 1, 2 and 3 a row (7 > 2 per), flat at 4 and 5 */
    expect(h.forms.map((x) => x.form.kind)).toEqual(['filed', 'filed', 'filed', 'flat', 'flat']);
    /* at 3 a row: 3 rows; the third and the sixth cards end a column, and the last card */
    expect(h.cards.map((c) => c.whole.includes(3))).toEqual([false, false, true, false, false, true, true]);
    expect(handVars(h)).toMatchObject({ '--provers-rows3': 3, '--provers-cols3': 3, '--provers-a4': 4 });
  });
  it('is ordered by the stored figures, not by the ones its cards round', () => {
    const r0 = ip.rungs[0];
    const s0 = r0?.systems[0];
    if (!r0 || !s0) throw new Error('no prover');
    const size = (v: number) => ({ v, unit: 'bytes', n: 3, min: v, max: v });
    /* 23.04 and 22.96 MB both print 23.0 MB */
    const systems = [
      { ...s0, id: 'larger', position: 1, proof_bytes: size(23.04e6) },
      { ...s0, id: 'smaller', position: 2, proof_bytes: size(22.96e6) },
    ];
    const r = { ...r0, systems };
    const h = (order: 'board' | 'size') => handOf(board({ ...ip, rungs: [r] }), r, order, false).cards;
    expect(h('size').map((c) => c.s.id)).toEqual(['smaller', 'larger']);
    expect(h('size').map((c) => c.lead)).toEqual(['23.0 MB', '23.0 MB']);
    expect(h('board').map((c) => c.s.id)).toEqual(['larger', 'smaller']);
  });
  it('a filed hand: the pointer draws out the strip under it, in its column', () => {
    const ids = ['a', 'b', 'c', 'd', 'e'];
    /* 300 px cards: a strip of 80 px; 3 rows: columns a b c, d e */
    expect(raisedAt({ x: 10, y: 10, cw: 300, rows: 3, ids })).toBe('a');
    expect(raisedAt({ x: 10, y: 170, cw: 300, rows: 3, ids })).toBe('c');
    expect(raisedAt({ x: 320, y: 500, cw: 300, rows: 3, ids })).toBe('e');
    expect(raisedAt({ x: 5000, y: 0, cw: 300, rows: 3, ids })).toBe('d');
  });
  it('knows the screen it was left for', () => {
    expect(famOf(null)).toBe(null);
    expect(famOf('/')).toBe('');
    expect(famOf('/m/gpt-2')).toBe('m');
    expect(famOf('/learn/integrity')).toBe(null);
  });
});

describe('the ledger', () => {
  const [a, b] = [B.system('flashprove'), B.system('sash')];
  it('two provers on two models: the models and their serving first, no bars', () => {
    if (!a || !b) throw new Error('two provers');
    const rows = ledgerRows(ip, a, b);
    expect(rows.slice(0, 2).map((r) => r.k)).toEqual(['model', 'serving']);
    for (const r of rows) if (r.kind === 'values') expect([r.a?.bar ?? null, r.b?.bar ?? null]).toEqual([null, null]);
  });
  it('one prover: its model across a row, its values on one side', () => {
    if (!a) throw new Error('a prover');
    const rows = ledgerRows(ip, a, null);
    expect(rows[0]).toMatchObject({ kind: 'whole', both: false, rung: a.rungRef });
    const proving = rows.find((r) => r.k === 'proving');
    expect(proving?.kind === 'values' && proving.a?.v.kind).toBe('fig');
    expect(proving?.kind === 'values' && proving.b).toBe(null);
  });
  it('a prover against itself on one model: bars as lengths of the larger', () => {
    if (!a) throw new Error('a prover');
    const px = a.proving_x;
    if (px?.v == null) throw new Error('a prover with a figure');
    const twin = { ...a, id: 'twin', proving_x: { ...px, v: px.v / 2 } };
    const proving = ledgerRows(ip, a, twin).find((r) => r.k === 'proving');
    expect(proving?.kind === 'values' && [proving.a?.bar, proving.b?.bar]).toEqual([1, 0.5]);
  });
});

describe("a model's figures", () => {
  it('the share of same tokens: its scale from 60 % (or lower), its first and last ticks at the ends', () => {
    for (const r of ip.rungs) {
      const fg = figures(B, r);
      if (!fg.fid) continue;
      expect(fg.fid.lo).toBeLessThanOrEqual(60);
      expect(fg.fid.ticks[0]?.at).toBe('start');
      expect(fg.fid.ticks.at(-1)?.at).toBe('end');
      expect(fg.fid.ticks.at(-1)?.text).toBe('100 %');
    }
  });
});
