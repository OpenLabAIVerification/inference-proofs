/* Learn as the frame knows it, against the old app: the title of every address (e2e/titles.ts, read from the old app),
   the address written one way (the rewrites of e2e/addresses.ts), the steps and their other names, the way back, the
   finder's entries and the addresses written for the prerender. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { STEPS } from '../../../e2e/addresses';
import { TITLES } from '../../../e2e/titles';
import { parse as parseAddr } from '../../app/addr';
import { board } from '../../app/board';
import { useFrame } from '../../app/store';
import { type DataName, parse } from '../../data/load';
import { addresses, canon, finder, type LearnSearch, meta, params, proverOf } from './def';
import { ctx } from './kinds';
import { steps } from './steps';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
const d = { board: board(read('ip')), view: read('view'), note: read('note') };
const S = steps(d.board.ip);

/* an address as the router hands it to the loader */
function read2(address: string) {
  const r = parseAddr(address);
  const q: LearnSearch = {};
  for (const k of ['prover', 'side', 'open', 'from'] as const) {
    const v = r.q.get(k);
    if (v != null) q[k] = v;
  }
  return { p: params(d, { a: r.path[1], b: r.path[2] }, q), q };
}
const canonOf = (address: string): string => {
  const { p, q } = read2(address);
  return canon(d, p, q);
};

afterEach(() => {
  useFrame.setState({ walked: null });
});

describe('the steps', () => {
  it('are the old list, in order', () => {
    expect(S.list.map((s) => s.id)).toEqual([...STEPS]);
  });
  it('are named by a number, an alias, a part of the card', () => {
    expect(S.list[S.index('3')]?.id).toBe('statement');
    expect(S.list[S.index('0')]?.id).toBe('request');
    expect(S.list[S.index('99')]?.id).toBe('card');
    expect(S.list[S.index('proof')]?.id).toBe('statement');
    expect(S.list[S.index('no_weight_file')]?.id).toBe('verify-check');
    expect(S.list[S.index('check:model')]?.id).toBe('model-check');
    expect(S.list[S.index('fidelity')]?.id).toBe('fidelity');
    expect(S.list[S.index('criterion:unforgeable')]?.id).toBe('integrity');
    expect(S.index('nope')).toBe(-1);
    expect(S.index('constructor')).toBe(-1);
  });
  it('print the card part by part, on the side the step prints', () => {
    expect(S.printedAt(0)).toEqual(['name', 'model', 'imprint', 'pin']);
    expect(S.printedAt(S.index('proving'))).toContain('replies-per-proof');
    expect(S.sideAt(S.index('proving'))).toBe('front');
    expect(S.sideAt(S.index('writing'))).toBe('back');
    expect(S.sideAt(S.index('standing'))).toBe('front');
    expect(S.partStep('one-time')).toBe('one-time-work');
    expect(S.partStep('checks')).toBe('run-check');
    expect(S.partStep('position')).toBe('standing');
    expect(S.partStep('name')).toBe('request');
  });
  it('Next and Previous pass over a step a prover has no figure for; its tab stays', () => {
    const fp = d.board.system('flashprove');
    if (!fp) throw new Error('no flashprove');
    /* flashprove with no proving multiple: the headline of the cost has no figure */
    const failed = { v: null, unit: 'ratio', n: null, min: null, max: null, reason: 'step_failed' };
    const c = ctx({ ...fp, proving_x: failed });
    expect(S.isNil(S.index('proving'), c)).toBe(true);
    expect(S.from(S.index('statement'), 1, c)).toBe(S.index('writing'));
    expect(S.from(S.index('writing'), -1, c)).toBe(S.index('statement'));
    expect(S.chapterStart(1, c)).toBe(S.index('writing'));
    expect(S.chapterStart(1, ctx({ ...fp, proving_x: { ...failed, v: 40.85, reason: undefined } }))).toBe(
      S.index('proving'),
    );
  });
  it('name the sixth check apart from the criterion', () => {
    expect(S.list[S.index('fidelity-check')]?.tab).toBe('Fidelity check');
    expect(S.list[S.index('fidelity-criterion')]?.title).toBe('Fidelity');
    expect(S.list[S.index('model-check')]?.tab).toBe('Model');
  });
});

describe('every address of Learn, as the old app titled it', () => {
  const list = Object.entries(TITLES).filter(([a]) => /^\/learn(\/|\?|$)/.test(a));
  it('covers the hub, the steps and the articles', () => {
    expect(list.length).toBeGreaterThan(100);
  });
  for (const [address, title] of list) {
    it(address, () => {
      expect(canonOf(address)).toBe(address);
      const { p, q } = read2(address);
      expect(`${meta(d, p, q).title}, Inference Proofs`).toBe(title);
      expect(meta(d, p, q).place).toBe('learn');
    });
  }
});

describe('an address written another way', () => {
  const REWRITES: [string, string][] = [
    ['/learn/3', '/learn/statement'],
    ['/learn/proof?prover=sash', '/learn/statement?prover=sash'],
    ['/learn/nope', '/learn'],
    ['/learn/request?prover=nobody', '/learn/request'],
    ['/learn/request?prover=flashprove&side=front', '/learn/request?prover=flashprove'],
    ['/learn/writing?prover=flashprove&side=back', '/learn/writing?prover=flashprove'],
    ['/learn/request?prover=flashprove&open=rule', '/learn/request?prover=flashprove'],
    ['/learn/model-check?open=rule&prover=sash', '/learn/model-check?prover=sash&open=rule'],
    ['/learn/read/nope', '/learn'],
    ['/learn/read/method?from=nope', '/learn/read/method'],
    ['/learn/read/method?prover=sash', '/learn/read/method'],
    ['/learn/read/method?from=3&prover=sash', '/learn/read/method?from=statement&prover=sash'],
    ['/learn?side=front', '/learn'],
    ['/learn?x=1', '/learn'],
  ];
  for (const [from, to] of REWRITES)
    it(from, () => {
      expect(canonOf(from)).toBe(to);
    });
});

describe('the way back', () => {
  const upOf = (a: string) => {
    const { p, q } = read2(a);
    return meta(d, p, q).up;
  };
  it('a step and an article go to the hub, the hub to Provers', () => {
    expect(upOf('/learn')).toBe('/');
    expect(upOf('/learn/request?prover=sash')).toBe('/learn');
    expect(upOf('/learn/read/method')).toBe('/learn');
  });
  it('an article opened from a step goes back to it', () => {
    expect(upOf('/learn/read/proof-of-inference?from=statement&prover=sash')).toBe('/learn/statement?prover=sash');
    expect(upOf('/learn/read/proof-of-inference?from=statement')).toBe('/learn/statement');
  });
});

describe('a screen whose address names no prover', () => {
  it("is walked with the board's first, whoever was walked with last", () => {
    useFrame.setState({ walked: 'sash' });
    const { p, q } = read2('/learn/request');
    expect(meta(d, p, q).title).toBe('One request, FlashProve 2, Learn');
    expect(proverOf(d.board, q.prover)?.id).toBe('flashprove');
  });
});

describe('the finder', () => {
  const f = finder(d);
  it('lists each step with its place, each article, and replies per proof', () => {
    expect(f.filter((e) => e.sub?.startsWith('Step ')).length).toBe(S.list.length + 1);
    expect(f.find((e) => e.label === 'Fidelity check')?.sub).toBe('Step 15 of 24');
    expect(f.find((e) => e.label === 'Fidelity' && e.sub?.startsWith('Step'))?.sub).toBe('Step 20 of 24');
    expect(f.find((e) => e.label === 'Replies per proof')?.href).toBe('/learn/proving');
    expect(f.filter((e) => e.sub === 'Article').map((e) => e.href)).toContain('/learn/read/method');
  });
});

describe('the addresses written for the prerender', () => {
  const list = addresses(d);
  it('are the hub, every step and every article, each written one way', () => {
    expect(list[0]).toBe('/learn');
    for (const s of STEPS) expect(list).toContain(`/learn/${s}`);
    for (const a of list) expect(canonOf(a)).toBe(a);
    expect(new Set(list).size).toBe(list.length);
  });
});
