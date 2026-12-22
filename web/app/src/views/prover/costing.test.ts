/* The cost section's one-time mark against a case worked by hand: the share the page prints is the level's, and the
   record's mark is the first reply from which the one-time work is at most that share of the total (STANDARD.md §4.2
   #8). */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { type DataName, parse } from '../../data/load';
import { costView, endedView, onceMark } from './costing';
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
    /* FlashProve: 27,495.8564 GPU-s once, 14.58189 GPU-s a further reply, a share of 0.05:
       (1 - 0.05) / 0.05 × 27,495.8564 / 14.58189 = 19 × 1,885.6167 = 35,826.7, so from the 35,827th reply */
    const fp = sys('flashprove');
    expect(view.constants?.one_time_share).toBe(0.05);
    expect(fp.once.seconds?.v).toBeCloseTo(27495.8564, 3);
    expect(fp.total_s?.v).toBeCloseTo(14.58189, 4);
    expect(onceMark(ctxOf(b, view, words, fp))).toMatchObject({
      share: 'at most 5 % of the total from ',
      marks: '35,827',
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

describe('the replies accepted', () => {
  /* three sessions of 120 requests; the verifier did not accept requests 60 and 61 of slot 3 (exit 2), so 358 of 360
     replies count (STANDARD.md §5.1) */
  const fp = sys('flashprove');
  const at = (replies: unknown) => ({
    ...view,
    rungs: view.rungs.map((r) => ({
      ...r,
      rows: r.rows.map((x) => (x.system === 'flashprove' ? { ...x, honest_accepted: 358, replies } : x)),
    })),
  });
  const not = (i: number) => ({ slot: 3, request_index: i, exit_code: 2, last_line: 'NOT PASSED' });
  const replies = (accepted: number[], refused: number[]) => ({
    asked: 120 * accepted.length,
    accepted: accepted.reduce((a, x) => a + x, 0),
    sessions: accepted.map((x, i) => ({ slot: i + 1, asked: 120, accepted: x })),
    not_accepted: refused.map(not),
  });
  it('gives the count over the replies asked, each session’s, and the exit code of each reply not accepted', () => {
    const c = ctxOf(b, at(replies([120, 120, 118], [60, 61])) as typeof view, words, fp);
    const line = conditions(c).accepted;
    for (const n of ['358 of 360', '120, 120, 118', '60 and 61', 'exit 2']) expect(line).toContain(n);
    expect(costView(c).taken).toContain('358 of 360');
  });
  it('prints no line where every reply was accepted', () =>
    expect(conditions(ctxOf(b, at(replies([120, 120, 120], [])) as typeof view, words, fp)).accepted).toBe(''));
});

describe('the two ways to use a prover, to scale', () => {
  it('serving, proving and writing are shares of the dearer bar, with a tick at each serving that fits', () => {
    /* FlashProve 2: 0.1918 GPU-s to serve, 0.7560 to prove, 13.83 to write; 0.7560 / 0.1918 = 3.94, so three ticks */
    const [alone, both] = costView(ctxOf(b, view, words, sys('flashprove'))).ways;
    expect(alone?.x).toBe('3.941');
    expect(alone?.scale?.proving).toBe(1);
    expect(alone?.scale?.served).toBeCloseTo(0.1918 / 0.756, 3);
    expect(alone?.scale?.ticks).toHaveLength(3);
    expect(both?.x).toBe('76.01');
    expect((both?.scale?.proving ?? 0) + (both?.scale?.writing ?? 0)).toBeCloseTo(1, 9);
    expect(both?.scale?.served).toBeCloseTo(0.1918 / 14.582, 4);
  });
  it('a figure the record lacks draws no bar', () => {
    const none = { ...sys('flashprove'), proving_s: null };
    for (const w of costView(ctxOf(b, view, words, none)).ways) expect(w.scale).toBeNull();
  });
});
