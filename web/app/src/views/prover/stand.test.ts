/* Where each prover stands on each criterion: what the drawing says is held or missing, against the facts of the record
   read by hand, and never held where the publisher states nothing. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { board } from '../../app/board';
import { type DataName, parse } from '../../data/load';
import { ctxOf } from './ctx';
import { secondsWords, standOf } from './stand';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
const b = board(read('ip'));
const view = read('view');
const words = read('prover');

function stand(id: string, criterion: string) {
  const s = b.system(id);
  if (!s) throw new Error(id);
  const c = ctxOf(b, view, words, s);
  const g = c.row?.glyph?.find((x) => x.id === criterion);
  const v = g ? standOf(c, g) : null;
  if (!v) throw new Error(`${id} ${criterion}`);
  return v;
}
const held = (id: string, criterion: string): string[] => {
  const d = stand(id, criterion).drawing;
  if (d.kind !== 'cells') throw new Error(d.kind);
  return d.cells.filter((x) => x.has).map((x) => x.key);
};
const place = (id: string): string[] => {
  const d = stand(id, 'no_trusted_party').drawing;
  return d.kind === 'trusted' ? d.steps.filter((x) => x.here).map((x) => x.key) : [];
};

describe('what a prover has', () => {
  it('Integrity', () => {
    /* q/2^128 has 128 bits and the fixed 2^-119 over 100 (STANDARD.md §8.2) */
    expect(held('flashprove', 'unforgeable')).toEqual(['basis', 'adversary', 'program', 'each', 'exponent']);
    /* its limit is for the 24 replies of a proof together */
    expect(held('flashprove-1', 'unforgeable')).toEqual(['basis', 'adversary']);
    expect(held('zkvm-inference', 'unforgeable')).toEqual(['adversary', 'program', 'each']);
    expect(held('sash', 'unforgeable')).toEqual([]);
    /* no limit stated: nothing is held */
    expect(held('deepprove', 'unforgeable')).toEqual([]);
  });
  it('Confidentiality', () => {
    expect(held('flashprove', 'weights_hidden')).toEqual(['given', 'stated', 'method']);
    for (const id of ['sash', 'zkvm-inference', 'deepprove']) expect(held(id, 'weights_hidden')).toEqual(['given']);
  });
  it('Formally verified', () => {
    expect(held('flashprove', 'machine_checked')).toEqual(['method', 'model', 'verifier']);
    expect(held('sash', 'machine_checked')).toEqual([]);
  });
  it('Trust assumptions', () => {
    expect(place('flashprove')).toEqual(['nobody']);
    expect(place('deepprove')).toEqual(['ceremony']);
  });
  it('Fidelity: a zone is as long as its share of 0 to 100 %', () => {
    const d = stand('flashprove', 'faithful_model').drawing;
    if (d.kind !== 'match') throw new Error('flashprove');
    /* the bar 69.93; (96.064 + 85.010) / 2 = 90.54; (98.974 + 96.064) / 2 = 97.52 */
    expect(d.zones.map((z) => Math.round((z.to - z.from) * 1000) / 10)).toEqual([69.9, 20.6, 7, 2.5]);
    expect(d.zones[0]?.from).toBe(0);
    expect(d.zones.at(-1)?.to).toBe(1);
    expect(d.me?.at).toBeCloseTo(0.968, 3);
  });
  it('Fidelity: the zone lit is the grade’s, and the prover’s figure lies in it', () => {
    for (const s of b.systems) {
      const d = stand(s.id, 'faithful_model').drawing;
      if (d.kind !== 'match' || !d.me) throw new Error(s.id);
      const at = d.me.at;
      const here = d.zones.filter((z) => z.here);
      expect(here).toHaveLength(1);
      expect(here.every((z) => at >= z.from && at <= z.to)).toBe(true);
    }
  });
});

describe('a multiple as a time', () => {
  it('one second of serving, proved', () => {
    expect(secondsWords(3.941)).toBe('3.9 seconds');
    expect(secondsWords(90)).toBe('1.5 minutes');
    /* 24,145 s / 3,600 = 6.707 h */
    expect(secondsWords(24145)).toBe('6.7 hours');
  });
});
