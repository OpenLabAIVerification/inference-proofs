/* A prover's page as the frame knows it, against the old app: the title of every address (e2e/titles.ts, read from
   the old app), the address written one way (the rewrites of e2e/addresses.ts), the way back, the place lit, the
   finder's entries and the addresses written for the prerender. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { TITLES } from '../../../e2e/titles';
import { criterion, deepDive, parse as parseAddr, proverMoved } from '../../app/addr';
import { board } from '../../app/board';
import { type DataName, parse } from '../../data/load';
import {
  addresses,
  canon,
  deepCanon,
  deepMeta,
  deepParams,
  finder,
  itemOk,
  meta,
  type ProverParams,
  params,
  partsOf,
  SECTIONS,
} from './def';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
const b = board(read('ip'));

/* an address as the router hands it to the loader: the parts of /p/{-$id}/{-$section}/{-$item} and the query */
function paramsOf(address: string): ProverParams {
  const r = parseAddr(address);
  const [, id, section, item] = r.path;
  const back = r.q.get('back');
  return params(b, { id, section, item }, back == null ? {} : { back });
}
const canonOf = (address: string): string | null => canon(b, paramsOf(address));

describe('every address of a prover’s page, as the old app titled it', () => {
  const list = Object.entries(TITLES).filter(([a]) => /^\/p\//.test(a) && !a.includes('/deep-dive'));
  it('covers the pages, the sections and the items', () => {
    expect(list.length).toBeGreaterThan(20);
  });
  for (const [address, title] of list) {
    it(address, () => {
      const p = paramsOf(address);
      const m = meta(b, p);
      expect(`${m.title}, Inference Proofs`).toBe(title);
      expect(m.up).toBe('/');
      expect(m.place).toBe('provers');
      /* the address is the one written: a known prover's is its canon, an unknown one is kept */
      expect(canon(b, p) ?? address).toBe(address);
    });
  }
});

describe('an address written another way', () => {
  const cases: [string, string, string | null][] = [
    ['an unknown section', '/p/flashprove/nothing', '/p/flashprove'],
    ['an unknown item', '/p/flashprove/cost/nothing', '/p/flashprove/cost'],
    ['an unknown criterion fold', '/p/flashprove/criteria/integrity-nope', '/p/flashprove/criteria'],
    ['an item of another section', '/p/flashprove/cost/integrity', '/p/flashprove/cost'],
    ['an unknown query key', '/p/flashprove?x=1', '/p/flashprove'],
    ['a back that is not 1', '/p/flashprove?back=yes', '/p/flashprove'],
    ['the back kept', '/p/sash/criteria/integrity?back=1', '/p/sash/criteria/integrity?back=1'],
    ['an unknown prover is left as typed', '/p/nobody/cost', null],
  ];
  for (const [why, from, to] of cases) it(why, () => expect(canonOf(from)).toBe(to));
});

describe('a criterion’s row on a card', () => {
  it('leads to that criterion on the page, an address the site writes', () => {
    const written = addresses(b);
    for (const s of b.systems)
      for (const c of s.criteria) {
        const a = criterion(s.id, c.name);
        expect(written).toContain(a);
        expect(canonOf(a)).toBe(a);
      }
    expect(criterion('flashprove', 'Formally verified')).toBe('/p/flashprove/criteria/formally-verified');
  });
});

describe('an address of the page before 2026-12-22', () => {
  const cases: [string, string | null, string | null][] = [
    ['statement', null, 'deep-dive/statement'],
    ['statement', 'claim-card', 'deep-dive/statement'],
    ['checks', null, 'runs'],
    ['checks', 'records', 'deep-dive/checks'],
    ['fidelity', null, 'criteria/fidelity'],
    ['fidelity', 'copies', 'deep-dive/fidelity'],
    ['sessions', null, 'runs'],
    ['cost', 'hardware', 'deep-dive/cost'],
    ['criteria', 'scope', 'deep-dive/security'],
    ['criteria', 'trust-assumptions-why', 'deep-dive/trust-assumptions'],
    ['criteria', 'integrity-evidence', 'deep-dive/integrity'],
    ['criteria', 'integrity', null],
    ['cost', null, null],
  ];
  const written = new Set(addresses(b));
  for (const [section, item, to] of cases)
    it(`${section}/${item ?? ''}`, () => {
      expect(proverMoved(section, item)).toBe(to);
      if (to) for (const s of b.systems) expect(written).toContain(`/p/${s.id}/${to}`);
    });
});

describe('the deep dive', () => {
  const s = b.system('sash');
  if (!s) throw new Error('sash is on the board');
  it('has a part a criterion, and an address each', () => {
    for (const c of s.criteria) expect(partsOf(s).map((x) => x.name)).toContain(c.name);
    for (const x of partsOf(s))
      expect(deepCanon(b, deepParams(b, { id: 'sash', part: x.id }))).toBe(deepDive('sash', x.id));
  });
  it('an unknown part is dropped, an unknown prover left as typed', () => {
    expect(deepCanon(b, deepParams(b, { id: 'sash', part: 'nope' }))).toBe('/p/sash/deep-dive');
    expect(deepCanon(b, deepParams(b, { id: 'nobody' }))).toBeNull();
  });
  it('leads back to the prover’s page', () => expect(deepMeta(b, { id: 'sash', part: null }).up).toBe('/p/sash'));
});

describe('the items a section has', () => {
  const s = b.system('flashprove');
  if (!s) throw new Error('flashprove is on the board');
  it('a criterion by its slug, on Criteria alone', () => {
    expect(itemOk(s, 'criteria', 'integrity')).toBe(true);
    expect(itemOk(s, 'criteria', 'integrity-what')).toBe(false);
    expect(itemOk(s, 'cost', 'integrity')).toBe(false);
  });
});

describe('the frame’s other knowledge', () => {
  it('/p alone is the frame’s page of nothing', () => {
    expect(meta(b, paramsOf('/p'))).toEqual({
      title: 'Page not found',
      description: '',
      place: null,
      up: '/',
    });
  });
  it('the finder lists a row a section and the deep dive, with no tag', () => {
    const f = finder(b);
    expect(f).toHaveLength(b.systems.length * (SECTIONS.length + 1));
    expect(f[0]).toEqual({
      label: 'FlashProve 2: Cost',
      kind: 'prover page',
      keys: 'FlashProve 2,Cost',
      href: '/p/flashprove/cost',
    });
    expect(f.every((e) => !('sub' in e))).toBe(true);
  });
  it('every address written is a titled address of the old app, and each is written once', () => {
    const list = addresses(b);
    expect(new Set(list).size).toBe(list.length);
    /* the old app had these two provers: a later prover's addresses have the same shape */
    const old = list.filter((a) => /^\/p\/(flashprove|sash)(\/|$)/.test(a));
    for (const a of old) expect(TITLES[a], a).toBeDefined();
    const titled = Object.keys(TITLES).filter((a) => /^\/p\/(flashprove|sash)(\/|$|\?)/.test(a) && !a.includes('?'));
    expect(new Set(old)).toEqual(new Set(titled));
    const shape = (who: string) =>
      new Set(list.filter((a) => `${a}/`.startsWith(`/p/${who}/`)).map((a) => a.slice(`/p/${who}`.length)));
    for (const s of b.systems) expect(shape(s.id), s.id).toEqual(shape('sash'));
  });
});
