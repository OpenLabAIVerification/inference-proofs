/* The walk's chrome and the drawing for a step, on the board: the screen an address shows, Previous and Next passing
   over a step a prover has no figure for, this screen's address for another side, the figures as Learn prints them,
   the reply's positions the proved copy picks apart. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { type DataName, parse } from '../../data/load';
import { costBodies, whyNot } from './cost';
import { drawView, missed } from './drawModel';
import { ctx } from './kinds';
import { figParts } from './lines';
import { hrefs, nav, screenOf } from './screen';
import { steps } from './steps';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
const b = board(read('ip'));
const S = steps(b.ip);
const sys = (id: string) => {
  const s = b.system(id);
  if (!s) throw new Error(`no prover ${id}`);
  return s;
};
const first = sys(b.systems[0]?.id ?? '');

describe('the screen', () => {
  it('is the hub, a step or the last step', () => {
    expect(screenOf(S, 'hub', null).k).toBe('hub');
    expect(screenOf(S, 'step', 'proving')).toMatchObject({ k: 'step', i: S.index('proving') });
    expect(screenOf(S, 'step', 'card')).toMatchObject({ k: 'final', i: S.LAST });
  });
  it('writes the side only where it is not the one the step prints, the first prover only on a step', () => {
    const sc = screenOf(S, 'step', 'proving');
    const H = hrefs(S, sc, first, first);
    expect(H.same(first.id, 'front', false)).toBe(`/learn/proving?prover=${first.id}`);
    expect(H.same(first.id, 'back', true)).toBe(`/learn/proving?prover=${first.id}&side=back&open=rule`);
    expect(hrefs(S, screenOf(S, 'hub', null), first, first).same(first.id, 'front', false)).toBe('/learn');
  });
  it('passes over a step the prover has no figure for, both ways', () => {
    /* flashprove with no proving multiple: the step after the headline has no figure */
    const failed = { v: null, unit: 'ratio', n: null, min: null, max: null, reason: 'step_failed' };
    const fp = { ...sys('flashprove'), proving_x: failed };
    const c = ctx(fp);
    const at = S.index('writing');
    expect(S.isNil(S.index('proving'), c)).toBe(true);
    const sc = screenOf(S, 'step', 'writing');
    const N = nav(S, c, sc, hrefs(S, sc, fp, first), 'Learn');
    expect(N?.next).toMatchObject({ k: 'step', title: S.list[S.from(at, 1, c)]?.title });
    expect(S.list[S.from(at, 1, c)]?.id).toBe('one-time-work');
    expect(S.list[S.from(S.index('one-time-work'), -1, c)]?.id).toBe('writing');
  });
  it('ends on the prover’s page after the last step', () => {
    const c = ctx(first);
    const sc = screenOf(S, 'step', 'card');
    expect(nav(S, c, sc, hrefs(S, sc, first, first), 'Learn')?.next).toEqual({
      k: 'end',
      to: `/p/${first.id}`,
      name: first.name,
    });
  });
});

describe('a figure as Learn prints it', () => {
  it('parts its numeral from the card’s units only', () => {
    expect(figParts('40.85×')).toEqual({ num: '40.85', unit: { k: 'x' } });
    expect(figParts('0.1918 GPU-s')).toEqual({ num: '0.1918', unit: { k: 'unit', t: 'GPU-s' } });
    expect(figParts('512 + 512')).toEqual({ num: '512 + 512', unit: null });
  });
});

describe('the drawing for a step', () => {
  it('spreads the positions the copy picks apart evenly, as many as the share leaves', () => {
    expect(missed(512, null).size).toBe(0);
    expect(missed(10, 80).size).toBe(2);
    expect([...missed(10, 80)]).toEqual([4, 9]);
  });
  it('names what a check alters and what the verifier answers', () => {
    const c = ctx(sys('flashprove'));
    const st = S.list[S.index('model-check')] ?? null;
    const v = drawView(st, c, [], '');
    expect(v.fx).toMatchObject({ alt: 'model', strike: false, caption: '1 weight altered' });
    expect(v.fxs).toContain('alt-model');
    expect(drawView(null, c, [], '').lit).toHaveLength(6);
  });
});

describe('a step with no figure for this prover', () => {
  /* FlashProve with no multiples, their reason "the step that records it failed" (NULL_WORD step_failed) */
  const why = 'the step that records it failed';
  const failed = { v: null, unit: 'ratio', n: null, min: null, max: null, reason: 'step_failed', why };
  const fp = sys('flashprove');
  const noX = { ...fp, proving_x: failed, total_x: failed };
  const E = { S, W: { D: read('learn'), PW: read('prover') }, NP: 1, NR: 1 };
  it("says the figure's own reason after not measured", () => {
    const c = ctx(noX);
    expect(whyNot(c, noX.proving_x)).toBe(why);
    for (const step of ['proving', 'writing'] as const)
      expect(costBodies(E)[step]?.(c).call, step).toEqual(
        expect.arrayContaining([{ k: 'nil' }, { k: 'post', text: why }]),
      );
  });
  it("says the model's serving cause where the serving is what is missing", () => {
    const served = b.rungs.find((r) => r.id === 'gpt-2')?.serving;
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
    const gpt2 = { ...served, seconds: missing, cause: 'no baseline run stored' };
    const c = ctx({ ...noX, rungRef: { ...noX.rungRef, serving: gpt2 } });
    expect(whyNot(c, noX.proving_x)).toBe('no baseline run stored');
  });
});
