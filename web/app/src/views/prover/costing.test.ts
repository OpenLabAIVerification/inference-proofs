/* The cost section's one-time mark against a case worked by hand: the share the page prints is the level's, and the
   record's mark is the first reply from which the one-time work is at most that share of the total (STANDARD.md §4.2
   #8). */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { type DataName, parse } from '../../data/load';
import { endedView, onceMark } from './costing';
import { ctxOf } from './ctx';
import { conditions } from './records';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
const b = board(read('ip'));
const view = read('view');
const words = read('prover');
const sys = (id: string) => {
  const s = b.system(id);
  if (!s) throw new Error(id);
  return s;
};

describe('the one-time mark', () => {
  it('prints the level’s share and the record’s first reply under it', () => {
    /* FlashProve: 1,780.0326 GPU-s once, 237.81203 GPU-s a further reply, a share of 0.05:
       (1 - 0.05) / 0.05 × 1,780.0326 / 237.81203 = 19 × 7.48503 = 142.2, so from the 143rd reply */
    const fp = sys('flashprove');
    expect(view.constants?.one_time_share).toBe(0.05);
    expect(fp.once.seconds?.v).toBeCloseTo(1780.0326, 3);
    expect(fp.total_s?.v).toBeCloseTo(237.81203, 4);
    expect(onceMark(ctxOf(b, view, words, fp))).toMatchObject({
      share: 'at most 5 % of the total from ',
      marks: '143',
    });
  });
  it('reads the share from the level, not from the page', () => {
    const tenth = { ...view, constants: { ...view.constants, one_time_share: 0.1 } };
    expect(onceMark(ctxOf(b, tenth, words, sys('sash')))?.share).toBe('at most 10 % of the total from ');
  });
  it('prints no mark where the record holds none', () => {
    const fp = sys('flashprove');
    const none = { ...fp, once: { ...fp.once, mark_replies: null } };
    expect(onceMark(ctxOf(b, view, words, none))).toBeNull();
  });
});

describe('the replies that ended early', () => {
  /* three sessions of 120 replies: 7, 5 and 10 ended at an end token (22 in all), 61,000 to 61,300 of their 61,440 reply
     tokens proved, 183,700 in all */
  const fp = sys('flashprove');
  const at = (ended: unknown) => ({
    ...view,
    rungs: view.rungs.map((r) => ({
      ...r,
      rows: r.rows.map((x) => (x.system === 'flashprove' ? { ...x, ended_early: ended } : x)),
    })),
  });
  it('prints the count and the tokens proved, each with n and its range a session', () => {
    const ended = {
      end_tokens: [200001, 200007, 200008],
      replies: { value: 22, unit: 'count', n: 3, stats: { min: 5, max: 10 } },
      tokens_proved: { value: 183700, unit: 'token', n: 3, stats: { min: 61000, max: 61300 } },
    };
    expect(endedView(ctxOf(b, at(ended) as typeof view, words, fp)).map((x) => [x.name, x.n])).toEqual([
      ['Ended early', '22'],
      ['Tokens proved', '183,700'],
    ]);
  });
  it('prints nothing for a row whose system declares no end tokens', () =>
    expect(endedView(ctxOf(b, at(undefined) as typeof view, words, fp))).toEqual([]));
});

describe('the fixed work of the prover’s start', () => {
  /* zkvm-inference: system.yaml names session_setup, and each of its three sessions' phases sum to its timed prove
     call within 1 %, so the work moved to the one-time work (STANDARD.md §4.3) */
  it('is printed where the adapter reports it, with each session’s check against its prove call', () => {
    const c = ctxOf(b, view, words, sys('zkvm-inference'));
    expect(c.row?.fixed).toMatchObject({ source: 'adapter', phases: ['session_setup'], tolerance: 0.01 });
    expect(c.row?.fixed?.sessions).toHaveLength(3);
    expect(conditions(c).fixed).not.toBe('');
  });
  it('prints nothing for a system that names no fixed phase', () =>
    expect(conditions(ctxOf(b, view, words, sys('sash'))).fixed).toBe(''));
});
