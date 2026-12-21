/* A row of figures with a figure missing: the words that stand for it, the size that holds them in their column, and
   the line under the row that says why, as the record names it. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { type Figure, IP } from '../../data/ip';
import { line } from './fit';
import { type Sys, world } from './index';
import { proverBack, proverFront } from './prover';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const ip = IP.parse(JSON.parse(readFileSync(path.join(dir, 'ip.json'), 'utf8')));
const W = world({ ip });
const B = board(ip);
const stored = B.system('flashprove');
if (!stored) throw new Error('no flashprove');
/* flashprove with every figure of its rows there, its verify time and its top-token agreement at given values */
const fp: Sys = {
  ...stored,
  verify_s: { v: 17.83, unit: 's/request', n: 3, min: 17.66, max: 18.07 },
  fidelity: { ...stored.fidelity, percent: 86.4, interval: [85.9, 86.9], n: 360 },
};

/* a figure missing for a reason, in the site's words (draw/words.py NULL_WORD) */
const none = (reason: string, why: string): Figure => ({
  v: null,
  unit: 's',
  n: null,
  min: null,
  max: null,
  reason,
  why,
});
const MISSING = 'a number it is calculated from is missing';
const FAILED = 'the step that records it failed';
/* the small size of a card in hand, in hundredths of its width (card.css --fd) */
const SMALL_HAND = 4.1;

describe('a row of figures with a figure missing', () => {
  it('prints not measured in its column', () => {
    const s: Sys = { ...fp, verify_s: none('missing_input', MISSING) };
    const row = proverFront(W, s, 'hand').figs;
    expect(row.items[1]?.value).toMatchObject({ at: 'nil', words: 'not measured' });
    /* the figures there keep the size they had: the widest of them, the proof size, is still there */
    expect(row.size).toBe(proverFront(W, fp, 'hand').figs.size);
  });
  it('on the back: the one-time work is not measured; replies per proof missing are not stated', () => {
    const s: Sys = { ...fp, replies_per_proof: null, once: { ...fp.once, seconds: none('step_failed', FAILED) } };
    const row = proverBack(W, s, 'hand').figs;
    expect(row.items.map((f) => (f.value.at === 'nil' ? f.value.words : null))).toEqual(['not stated', 'not measured']);
  });
});

describe('the fit of a row with a figure missing', () => {
  it('holds the words of a missing figure in their column, at the small size of a card in hand', () => {
    const s: Sys = { ...fp, proof_bytes: none('x', MISSING), once: { ...fp.once, seconds: none('x', MISSING) } };
    const front = proverFront(W, s, 'hand').figs.items[0]?.value;
    const back = proverBack(W, s, 'hand').figs.items[1]?.value;
    if (front?.at !== 'nil' || back?.at !== 'nil') throw new Error('not missing');
    expect(front.size * line('not measured', 800, 0.035)).toBeLessThanOrEqual(24);
    expect(back.size * line('not measured', 800, 0.035)).toBeLessThanOrEqual(38);
    expect(Math.min(front.size, back.size)).toBeGreaterThan(SMALL_HAND);
  });
});
