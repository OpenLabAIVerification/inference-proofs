/* The page's formatter and words, each against a case worked by hand. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import type { Check } from '../../data/ip';
import { type DataName, parse } from '../../data/load';
import { ctxOf, stepTo } from './ctx';
import { span, vfig } from './figures';
import { critView, fill } from './grading';
import { copyName, copyTerm, noteOf, runDir, runName, spell } from './names';
import { resolveHtml } from './resolve';
import { logScale, logTicks, pWords } from './scale';
import { factsOf, modelWords, nameParts, rankOf, standingWords } from './standing';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
const b = board(read('ip'));
const view = read('view');
const words = read('prover');
const fig = (v: number | null, o: { n?: number; min?: number; max?: number } = {}) => ({
  v,
  unit: null,
  n: o.n ?? null,
  min: o.min ?? null,
  max: o.max ?? null,
});

describe('n and range', () => {
  it('a multiple', () =>
    expect(span(fig(40.85, { n: 3, min: 40.69, max: 41.11 }), 'x')).toBe('n = 3 · 40.69 to 41.11×'));
  it('two ends that print alike say how close they are', () => {
    expect(span(fig(1.2345, { min: 1.23451, max: 1.23452 }), 's')).toBe('range under 0.001 s');
    expect(span(fig(1234, { min: 1234.1, max: 1234.2 }), 'gpus')).toBe('range under 1 GPU-s');
  });
  it('a measured zero has no range, a missing figure no words', () => {
    expect(span(fig(0, { n: 2, min: 0, max: 0 }), 'gpus')).toBe('n = 2');
    expect(span(fig(null, { n: 2 }), 'gpus')).toBe('');
  });
});

describe('a figure of the view', () => {
  it('GPU-seconds, with its range', () =>
    expect(vfig({ value: 1780.2, unit: 'gpu_s', n: 3, stats: { min: 1700, max: 1800 } })).toEqual({
      num: '1,780',
      unit: 'GPU-s',
      range: '1,700 to 1,800',
      n: 3,
    }));
  it('a count is a whole number; ends that print alike are no range', () =>
    expect(vfig({ value: 143.4, unit: 'count', stats: { min: 143.1, max: 143.2 } })).toEqual({
      num: '143',
      unit: 'replies',
      range: '',
      n: undefined,
    }));
  it('no value, no figure', () => expect(vfig({ value: null, unit: 'ratio' })).toBeNull());
});

describe('words', () => {
  it('the standing, in one shape', () => {
    const c = (state: Check['state'], cause: string | null = null) => ({
      id: state,
      name: state,
      state,
      cause,
      note: null,
    });
    expect(standingWords({ checks: [c('held'), c('held')] })).toBe('2 of 2 checks passed');
    expect(standingWords({ checks: [c('held'), c('undecided', 'not run'), c('undecided', 'not run')] })).toBe(
      '1 of 3 checks passed, 2 not run yet',
    );
    expect(standingWords({ checks: [c('held'), c('failed'), c('undecided', 'other')] })).toBe(
      '1 of 3 checks passed, 1 failed, 1 not decided',
    );
  });
  it('the model', () => {
    expect(modelWords({ publisher: 'Meta', parameters_total: 4e11, parameters_active: 1.7e10 })).toBe(
      'Meta · Mixture of experts, 400B total, 17B active',
    );
    expect(modelWords({ publisher: 'Meta', parameters_total: 8.03e9, parameters_active: 8.03e9 })).toBe(
      'Meta · Dense, 8.03B',
    );
  });
  it('a run, its folder, a note that names runs, a control spelled out', () => {
    expect(runName('2026-11-11-flashprove-maverick-hosted-1')).toBe('2026-11-11 · 1');
    expect(runName('setup')).toBe('setup');
    expect(runDir('results/v1/flashprove/2026-11-11-flashprove-x-1/run.json')).toBe('2026-11-11-flashprove-x-1');
    expect(noteOf('P1: 2026-11-11-sash-a-2; C3: none')).toBe('P1: 2026-11-11 · 2; C3: none');
    expect(spell('P1: no trial stored')).toBe('Proving with one modified weight (P1): no trial stored');
    expect(spell('C1 at the first position: x')).toBe('Changing the first reply token (C1): x');
  });
  it('the copies', () => {
    expect(copyName('q4_k_m')).toBe('4-bit copy');
    expect(copyName('reference-again')).toBe('original model (rerun)');
    expect(copyTerm('q8_0')).toBe('q8-0-and-q4-k-m');
    expect(copyTerm('q2_k')).toBe('quantization');
  });
  it('a sentence is printed only when every slot has a record', () => {
    expect(fill('{batch} replies', { batch: 24 })).toBe('24 replies');
    expect(fill('{batch} replies at {fitted}', { batch: 24, fitted: null })).toBeNull();
  });
  it('a p-value: two figures, a bound at the floor', () => {
    expect(pWords(0.0123, null, 999)).toEqual({ head: 'p = 0.012', sup: null, tail: '' });
    expect(pWords(0.001, null, 999)).toEqual({ head: 'p < 0.0010', sup: null, tail: ', the test’s floor' });
    expect(pWords(1 / 10000, null, 9999)).toEqual({ head: 'p < 1.0 × 10', sup: '−4', tail: ', the test’s floor' });
    /* a mantissa that rounds up to 10 is printed so */
    expect(pWords(1 / 10001, null, 10000)?.head).toBe('p < 10.0 × 10');
    expect(pWords(2 ** -20, { method: 'exact', n: 20 }, null)).toEqual({
      head: 'p = 9.5 × 10',
      sup: '−7',
      tail: ', the test’s floor',
    });
  });
  it('a log scale: whole decades', () => {
    const sc = logScale(2.153, 2669);
    expect(sc.ticks).toEqual([0, 1, 2, 3, 4]);
    expect(sc.at(1000)).toBe(0.75);
    expect(sc.word(3)).toBe('1,000');
  });
});

describe('the board read for a page', () => {
  const s = b.system('flashprove');
  const sash = b.system('sash');
  if (!s || !sash) throw new Error('the board holds both provers');
  it('one prover on its model: no place printed, and the arrows stay', () => {
    expect(rankOf(sash)).toBeNull();
    expect(stepTo(b, sash, 1).id).toBe('sash');
  });
  it('an earlier version holds no place, whatever else it holds, and leads to the current one', () => {
    const old = b.system('flashprove-1');
    if (!old) throw new Error('the board holds an earlier version');
    expect(old.position).toBeNull();
    expect(rankOf(old)).toMatchObject({ kind: 'earlier', newer: { id: 'flashprove' } });
    expect(rankOf(s)).toBeNull();
    expect(factsOf(ctxOf(b, view, words, s)).find((f) => f.k === 'Earlier version')).toMatchObject({
      versions: [{ id: 'flashprove-1' }],
    });
    expect(factsOf(ctxOf(b, view, words, old)).some((f) => f.k === 'Earlier version')).toBe(false);
  });
  it('a place among the ranked rows; a passed row without a required figure is incomplete, not ranked', () => {
    const ranked = (id: string, position: number) => ({ ...s, id, passed: true, position });
    const rung = { ...s.rungRef, systems: [ranked('a', 1), ranked('b', 2), { ...s, id: 'c', position: null }] };
    expect(rankOf({ ...ranked('b', 2), rungRef: rung })).toEqual({ kind: 'place', position: 2, of: 'of 2 ranked' });
    const miss = { figure: 20, name: 'Stated security level', reason: 'not read at the pin' };
    expect(rankOf({ ...s, passed: true, position: null, incomplete: [miss] })).toEqual({
      kind: 'none',
      words: 'Incomplete, not ranked',
    });
    expect(rankOf({ ...s, passed: false, position: null, incomplete: [miss] })).toBeNull();
  });
  it('a criterion: its slots, its counts, the sentences written for its record', () => {
    const c = ctxOf(b, view, words, s);
    const crit = s.criteria[0];
    if (!crit) throw new Error('a criterion');
    const v = critView(c, crit, 0);
    expect(v.slug).toBe('integrity');
    expect(v.counts.split(' · ')[0]).toBe(`Quotes (${v.g?.quotes?.length})`);
    /* the missing items are numbered through the row, and the steps reached hold none */
    const items = v.steps.flatMap((st) => st.items);
    expect(items.map((it) => it.n)).toEqual(items.map((_, i) => i + 1));
    expect(v.steps.filter((st) => st.reached).flatMap((st) => st.items)).toEqual([]);
    expect(v.track.split('. ')).toHaveLength(3);
  });
  it('a name keeps its hyphenated words whole', () =>
    expect(nameParts('Llama 4 Maverick-17B x')).toEqual([
      { at: 0, text: 'Llama 4 ', whole: false },
      { at: 8, text: 'Maverick-17B', whole: true },
      { at: 20, text: ' x', whole: false },
    ]));
  it('an axis of many decades names every other one, the last always', () => {
    const t = logTicks(logScale(1, 1e6));
    expect(t.map((x) => x.words)).toEqual(['1', null, '100', null, '10,000', null, '1,000,000']);
    expect(t.map((x) => x.anchor)).toEqual(['start', 'middle', 'middle', 'middle', 'middle', 'middle', 'end']);
  });
  it('the site’s links resolved', () => {
    const url = (a: string) => `/app${a}`;
    expect(resolveHtml('<a data-to="page#ck-model">x</a>', 'sash', url, false)).toBe(
      '<a href="/app/p/sash/checks" class="lnk">x</a>',
    );
    expect(resolveHtml('<a data-to="glossary#commitment">x</a>', 'sash', url, false)).toBe(
      '<a href="/app/glossary/commitment" class="term">x</a>',
    );
    expect(resolveHtml('<a href="https://x.org" target="_blank">x</a>', 'sash', url, true)).toBe(
      '<a href="https://x.org" target="_blank" class="ext">x</a>',
    );
    expect(resolveHtml('<a data-c="qt" href="https://x.org">x</a>', 'sash', url, true)).toBe(
      '<a data-c="qt" href="https://x.org">x</a>',
    );
    expect(resolveHtml('<a href="https://x.org">x</a>', 'sash', url, false)).toBe('<a href="https://x.org">x</a>');
    const t =
      '<table data-c="scard"><thead><tr><td></td><th>Bound, as stated</th></tr></thead><tbody><tr><th>Soundness</th><td><a href="https://x.org">100 bits</a></td></tr></tbody></table>';
    expect(resolveHtml(t, 'sash', url, true)).toBe(
      '<table data-c="scard" aria-label="Stated security scope"><thead><tr><td></td><th>Bound, as stated</th></tr></thead><tbody><tr><th>Soundness</th><td><a href="https://x.org" aria-label="100 bits: Soundness, Bound, as stated" class="ext">100 bits</a></td></tr></tbody></table>',
    );
  });
});
