/* The committed data (web/app/data/) against the schemas: what a preview deployment serves is what the app reads. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { Figure } from './ip';
import { NAMES, parse } from './load';

const dir = path.resolve(__dirname, '..', '..', 'data');

describe('the committed data', () => {
  for (const name of NAMES) {
    it(`data/${name}.json fits its schema`, () => {
      expect(() => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'))).not.toThrow();
    });
  }
});

describe('a figure', () => {
  const none = { v: null, unit: 'gpu_s/request', n: null, min: null, max: null };
  it("holds a value, or none with its reason as stored and in the site's words", () => {
    expect(Figure.safeParse({ ...none, v: 0.19 }).success).toBe(true);
    expect(
      Figure.safeParse({ ...none, reason: 'missing_input', why: 'a number it is calculated from is missing' }).success,
    ).toBe(true);
    expect(Figure.safeParse(none).success).toBe(false);
    expect(Figure.safeParse({ ...none, reason: 'missing_input' }).success).toBe(false);
    expect(Figure.safeParse({ ...none, v: 0.19, reason: 'missing_input', why: 'a number' }).success).toBe(false);
  });
  it('missing in the committed data says why in words', () => {
    const ip = parse('ip', readFileSync(path.join(dir, 'ip.json'), 'utf8'));
    /* no rung lacks its serving figure today: one made missing parses only with its reason and its words */
    const had = ip.rungs.find((r) => r.id === 'gpt-2')?.serving.seconds;
    const gone = { ...had, v: null, n: null, min: null, max: null, reason: 'missing_input' };
    expect(Figure.safeParse(gone).success).toBe(false);
    expect(Figure.safeParse({ ...gone, why: 'a number it is calculated from is missing' }).success).toBe(true);
  });
});
