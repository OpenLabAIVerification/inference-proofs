/* The card's reading of the record: the standing in words and the forms that fit, the words of the checks, the copies,
   the inks, the two questions, the grades that rest on our reading, the sizes type is set at, the parts of the print
   and the roll of a numeral. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { type Check, IP } from '../../data/ip';
import { View } from '../../data/view';
import {
  ask,
  checkWords,
  copies,
  figSize,
  fitTwo,
  ink,
  label,
  leadSize,
  markOf,
  miniWide,
  modelFront,
  nameSize,
  nilSize,
  partSide,
  parts,
  printed,
  proverBack,
  proverFront,
  reading,
  type Sys,
  smallName,
  standing,
  withAsks,
  world,
} from './index';
import { rollPlan } from './roll';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const ip = IP.parse(JSON.parse(readFileSync(path.join(dir, 'ip.json'), 'utf8')));
const view = View.parse(JSON.parse(readFileSync(path.join(dir, 'view.json'), 'utf8')));
const W = world({ ip, view });
const B = board(ip);
const sys = (id: string): Sys => {
  const s = B.system(id);
  if (!s) throw new Error(id);
  return s;
};
const stored = sys('flashprove');
/* flashprove as a prover that passed, with every figure: its model check is not decided in the stored data, and its
   verify time is missing */
const fp: Sys = {
  ...stored,
  passed: true,
  standing: 'Passed',
  checks: stored.checks.map((c) => ({ ...c, state: 'held', cause: null })),
  incomplete: [],
  verify_s: { v: 17.83, unit: 's/request', n: 3, min: 17.66, max: 18.07 },
};
const sash = sys('sash');
/* flashprove with some of its checks in other states, and not passed */
const fake = (states: Partial<Check>[]): Sys => ({
  ...fp,
  passed: false,
  checks: fp.checks.map((c, i) => ({ ...c, ...(states[i] ?? {}) })),
});
/* the board with SASH's control suite not run yet: its second to fifth checks not run, so not passed (the forms of a
   standing are fitted against the whole board, so the board is built with it) */
const ipNotRun: typeof ip = {
  ...ip,
  rungs: ip.rungs.map((r) => ({
    ...r,
    systems: r.systems.map((s) =>
      s.id === 'sash'
        ? {
            ...s,
            passed: false,
            position: null,
            standing: 'Not passed yet',
            checks: s.checks.map((c, i) => (i >= 1 && i <= 4 ? { ...c, state: 'undecided', cause: 'not run' } : c)),
          }
        : s,
    ),
  })),
};
const WNotRun = world({ ip: ipNotRun, view });
const notRun = ((): Sys => {
  const s = board(ipNotRun).system('sash');
  if (!s) throw new Error('sash');
  return s;
})();
const words = (s: Sys, w = W) => {
  const st = standing(w, s);
  return { detail: st.detail, long: st.long, mid: st.mid, short: st.short };
};

describe('a figure missing', () => {
  /* flashprove with no multiple, its reason "the step that records it failed" (NULL_WORD step_failed) */
  const failed = { v: null, unit: 'ratio', n: null, min: null, max: null, reason: 'step_failed' };
  const why = 'the step that records it failed';
  const noX = { ...fp, proving_x: { ...failed, why }, total_x: { ...failed, why } };
  it("prints the figure's own reason after not measured", () => {
    expect(proverFront(W, noX, 'hand').proving).toMatchObject({ at: 'nil', words: 'not measured', cause: why });
    expect(proverBack(W, noX, 'hand').total).toMatchObject({ at: 'nil', words: 'not measured', cause: why });
    expect(label(W, { kind: 'prover', data: noX }, 'front')).toContain(`vs. serving: not measured, ${why}.`);
  });
  it("prints the model's serving cause where the serving is what is missing", () => {
    const served = ip.rungs.find((r) => r.id === 'gpt-2');
    if (!served) throw new Error('no GPT-2');
    /* the rung as it was before its baseline ran */
    const missing = {
      v: null,
      unit: 'gpu_s/request',
      n: null,
      min: null,
      max: null,
      reason: 'missing_input',
      why: 'a number it is calculated from is missing',
    };
    const gpt2 = {
      ...served,
      serving: { ...served.serving, seconds: missing, cause: 'no baseline run stored' },
    };
    expect(modelFront(gpt2).lead).toMatchObject({ at: 'nil', cause: 'no baseline run stored' });
    const r = fp.rungRef;
    if (!r) throw new Error('no model');
    const unserved = {
      ...r,
      serving: { ...r.serving, seconds: gpt2.serving.seconds, cause: 'no baseline run stored' },
    };
    const both = { ...noX, rungRef: unserved };
    expect(proverFront(W, both, 'hand').proving).toMatchObject({ cause: 'no baseline run stored' });
    /* no cause of its own: the serving's reason, in the site's words */
    expect(modelFront({ ...unserved, serving: { ...unserved.serving, cause: null } }).lead).toMatchObject({
      cause: 'a number it is calculated from is missing',
    });
  });
});

describe('standing', () => {
  it('a prover that passed', () => {
    expect(words(fp)).toEqual({
      detail: '6 of 6 checks passed',
      long: '6 of 6 checks passed',
      mid: '6 of 6 checks passed',
      short: '6 of 6 checks passed',
    });
    expect(standing(W, fp).rank).toBeNull();
  });
  it('checks not run yet are ours, and the count fits throughout the header', () => {
    const st = standing(WNotRun, notRun);
    expect(words(notRun, WNotRun)).toEqual({
      detail: '4 of 6 checks not run yet',
      long: '4 of 6 checks not run yet',
      mid: '4 of 6 checks not run yet',
      short: '4 of 6 checks not run yet',
    });
    expect([st.word, st.cause, st.ours, st.passed]).toEqual(['Not passed yet', 'not run', true, false]);
  });
  it('one or two checks are named, more are counted', () => {
    expect(words(fake([{ state: 'failed' }])).detail).toBe('Run check failed');
    expect(words(fake([{ state: 'failed' }, { state: 'failed' }])).detail).toBe('Run failed, Model failed');
    expect(words(fake([{ state: 'failed' }, { state: 'failed' }, { state: 'failed' }])).detail).toBe(
      '3 of 6 checks failed',
    );
    expect(words(fake([{ state: 'undecided', cause: 'the verifier refused the proof' }])).detail).toBe(
      'Run check not decided',
    );
    expect(words(fake([{ state: 'undecided' }, { state: 'undecided' }, { state: 'undecided' }])).detail).toBe(
      '3 of 6 checks not decided',
    );
  });
  it('failed and not run yet, in the form each width holds', () => {
    expect(
      words(
        fake([{ state: 'failed' }, { state: 'undecided', cause: 'not run' }, { state: 'undecided', cause: 'not run' }]),
      ),
    ).toEqual({
      detail: '1 of 6 checks failed, 2 not run yet',
      long: '1 of 6 checks failed, 2 not run yet',
      mid: '1 of 6 checks failed, 2 not run yet',
      short: '1 of 6 checks failed, 2 not run yet',
    });
  });
  it('a place among the ranked provers, the figure an incomplete one lacks, or none', () => {
    const r = fp.rungRef;
    if (!r) throw new Error('no model');
    const ranked = (id: string, position: number): Sys => ({ ...fp, id, position });
    const rung = {
      ...r,
      systems: [ranked('a', 1), ranked('b', 2), ranked('c', 3), { ...fp, id: 'd', position: null }],
    };
    expect(standing(W, { ...ranked('b', 2), rungRef: rung }).rank).toEqual({
      at: 'placed',
      n: 2,
      of: 3,
      word: '2nd',
      long: 'of 3',
      short: 'of 3',
    });
    /* alone in its rank: no place to print */
    expect(standing(W, { ...ranked('a', 1), rungRef: { ...r, systems: [ranked('a', 1)] } }).rank).toBeNull();
    const miss = { figure: 20, name: 'Stated security level', reason: 'not read at the pin' };
    expect(standing(W, { ...fp, position: null, incomplete: [miss] }).rank).toEqual({
      at: 'incomplete',
      figure: 'Stated security level',
      reason: 'not read at the pin',
    });
    expect(standing(W, { ...fp, passed: false, position: null, incomplete: [miss] }).rank).toBeNull();
  });
});

describe('the words of the checks', () => {
  it('passed, and not run yet', () => {
    const w = checkWords(notRun);
    expect(notRun.checks.map(w)).toEqual([
      ['Passed', 'Passed'],
      ['Not run yet', 'Not run yet'],
      ['Not run yet', 'Not run yet'],
      ['Not run yet', 'Not run yet'],
      ['Not run yet', 'Not run yet'],
      ['Passed', 'Passed'],
    ]);
  });
  it('a cause, in the fullest form that fits beside the longest name', () => {
    const s = fake([
      { state: 'undecided', cause: 'the verifier refused the proof' },
      { state: 'undecided', cause: 'no record' },
    ]);
    expect(s.checks.slice(0, 2).map(checkWords(s))).toEqual([
      ['the verifier refused the proof', 'the verifier refused the proof'],
      ['no record', 'no record'],
    ]);
  });
});

describe('copies, inks, questions, readings', () => {
  it('the standard copies with a measured share, most bits first', () => {
    /* matches at fresh positions over fresh positions, pooled over Maverick's 360 replies */
    expect(copies(B.rung('llama-4-maverick')).map((c) => [c.name, c.percent])).toEqual([
      ['8-bit copy', (174467 / 181627) * 100],
      ['4-bit copy', (154053 / 181304) * 100],
      ['3-bit copy', (125306 / 179217) * 100],
      ['2-bit copy', (108646 / 177283) * 100],
    ]);
    /* matches at fresh positions over fresh positions, pooled over GPT-2's 15 replies */
    expect(copies(B.rung('gpt-2')).map((c) => [c.name, c.percent])).toEqual([
      ['8-bit copy', (577 / 663) * 100],
      ['4-bit copy', (351 / 477) * 100],
      ['3-bit copy', (431 / 647) * 100],
      ['2-bit copy', (186 / 359) * 100],
    ]);
    expect(copies(null)).toEqual([]);
  });
  it('one ink a model, by its place on the ladder', () => {
    expect(ip.rungs.map((r) => ink(W, r))).toEqual(['#9a7bff', '#ff62b0', '#3ed3f5']);
    expect(ink(W, null)).toBe('#c9ccd6');
    expect(ink(W, { id: 'zzz' })).toBe('#ff62b0');
  });
  it('two questions put so that Met is their yes, the record left as read', () => {
    const c = fp.criteria.find((x) => x.id === 'unforgeable');
    if (!c) throw new Error('no criterion');
    expect(ask(c)).toBe('Are fake replies ruled out?');
    expect(c.ask).toBe('Could a fake reply pass verification?');
    const changed = withAsks(ip);
    expect(changed.criteria_asks).toEqual({
      unforgeable: 'Are fake replies ruled out?',
      weights_hidden: 'Does a proof keep the model weights secret?',
      faithful_model: 'Does the proved model answer like the original?',
      machine_checked: 'Has a proof assistant checked that fake replies are rejected?',
      no_trusted_party: 'Does checking work without a trusted setup or party?',
    });
    expect(ip.criteria_asks).toMatchObject({ unforgeable: 'Could a fake reply pass verification?' });
    expect(changed.rungs[0]?.systems[0]?.criteria.map((x) => x.ask)[0]).toBe('Are fake replies ruled out?');
  });
  it('a grade that rests on our reading', () => {
    expect([
      reading(W, fp, 'unforgeable'),
      reading(W, fp, 'faithful_model'),
      reading(W, sash, 'no_trusted_party'),
      reading(W, sash, 'unforgeable'),
    ]).toEqual([true, false, true, false]);
    expect(reading(world({ ip }), fp, 'unforgeable')).toBe(false);
  });
});

describe('the sizes type is set at', () => {
  it('a name, a lead figure, a word with no figure', () => {
    expect(nameSize('FlashProve', 13.4, 88.8, 6.2)).toEqual({ ns: 13.4, long: false });
    expect(nameSize('Llama 4 Maverick', 13.4, 88.8, 6.2)).toEqual({ ns: 12.3, long: false });
    expect(leadSize('40.85', 26.5)).toBe(26.5);
    expect(leadSize('1,240', 17)).toBe(17);
    expect(nilSize('not measured', 15)).toBe(15);
  });
  it('the figures of a row share one size', () => {
    expect(figSize(['18.78 MB', '17.83 s', '86.4 %'], 24, 8.6, 'hand')).toBe(8.6);
    expect(figSize(['18.78 MB', '17.83 s', '86.4 %'], 24, 8.6, 'table')).toBe(8.54);
  });
  it('words on two balanced lines', () => {
    expect(fitTwo('no public verifier', 13, 87, 7)).toEqual({ size: 13, lines: ['no public', 'verifier'] });
    expect(fitTwo('licence', 13, 87, 7).lines).toEqual(['licence']);
  });
  it('small cards', () => {
    /* 62 at least, wider where a row's proving multiple is longer */
    expect(miniWide(ip)).toBeGreaterThanOrEqual(62);
    expect(smallName('19 systems not run', 106, 17, true)).toEqual({ two: false, size: 13.5 });
  });
});

describe('the parts of the print', () => {
  it('a prover, front and back', () => {
    const p = parts(W, { kind: 'prover', data: fp });
    expect(p.front).toEqual([
      'name',
      'standing',
      'proving',
      'model',
      'replies-per-proof',
      'proof-size',
      'verify-time',
      'fidelity',
      'criteria',
      ...fp.criteria.map((c) => `criterion:${c.id}`),
      'imprint',
    ]);
    expect(parts(W, { kind: 'prover', data: sash }).back).toContain('pin');
    expect(p.back).not.toContain('pin');
    expect(partSide(W, { kind: 'prover', data: fp }, 'one-time', 'front')).toBe('back');
    expect(partSide(W, { kind: 'prover', data: fp }, 'replies-per-proof', 'front')).toBe('front');
    expect(partSide(W, { kind: 'prover', data: fp }, 'proving', 'back')).toBe('front');
    expect(partSide(W, { kind: 'prover', data: fp }, 'total', 'front')).toBe('back');
    expect(parts(W, { kind: 'prover', data: fp }, 'mini')).toEqual({ front: [], back: [] });
  });
  it("pointing at a passed front's standing points at its filled field; elsewhere at the standing", () => {
    const at = (data: Sys, side: 'front' | 'back') =>
      markOf(W, { kind: 'prover', data }, 'hand', side, 'standing', 'key');
    expect(at(fp, 'front')).toEqual({ at: 'part', part: 'proving', side: 'front', look: 'key' });
    expect(at(fp, 'back')).toEqual({ at: 'part', part: 'standing', side: 'back', look: 'key' });
    expect(at({ ...fp, passed: false }, 'front')).toEqual({ at: 'part', part: 'standing', side: 'front', look: 'key' });
  });
  it('a part is printed when it, or a part inside it, is kept', () => {
    const it = { kind: 'prover', data: fp } as const;
    const keep = new Set(['criterion:unforgeable']);
    expect(printed(it, 'criteria', keep)).toBe(true);
    expect(printed(it, 'criterion:weights_hidden', keep)).toBe(false);
    expect(printed(it, 'checks', new Set(['check:run']))).toBe(true);
    expect(printed(it, 'proving', new Set(['replies-per-proof']))).toBe(true);
    expect(printed(it, 'imprint', null)).toBe(true);
  });
});

describe('the roll of a numeral', () => {
  it('each column the short way round, a new column from a blank', () => {
    const strips = (a: string, b: string) => rollPlan(a, b).map((c) => c.strip?.map((x) => x.ch).join('') ?? null);
    expect(strips('19', '120')).toEqual(['\u00a01', '12', '90']);
    expect(strips('8', '1')).toEqual(['8901']);
    expect(strips('2', '7')).toEqual(['234567']);
    expect(rollPlan('40.85', '40.86').map((c) => c.strip?.length ?? 0)).toEqual([0, 0, 0, 0, 2]);
  });
});
