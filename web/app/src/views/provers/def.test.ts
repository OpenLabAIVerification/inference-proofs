/* The Provers views as the frame knows them, against the old app: the title of every address (e2e/titles.ts, read from
   the old app), the address written one way (the rewrites of e2e/addresses.ts), the way back, the finder's entries and
   the addresses written for the prerender. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { TITLES } from '../../../e2e/titles';
import { parse as parseAddr } from '../../app/addr';
import { board } from '../../app/board';
import { parse } from '../../data/load';
import {
  addresses,
  axesCanon,
  axesMeta,
  axesParams,
  finder,
  homeCanon,
  homeMeta,
  homeParams,
  modelMeta,
  notRunCanon,
  notRunMeta,
  notRunParams,
  putBack,
  sideCanon,
  sideMeta,
  sideParams,
} from './def';

const dir = path.resolve(__dirname, '..', '..', '..', 'data');
const B = board(parse('ip', readFileSync(path.join(dir, 'ip.json'), 'utf8')));

/* an address as the router hands it to the loaders: the address written one way, and the view's Meta */
function read(address: string): { canon: string; title: string; up: string | null } | null {
  const r = parseAddr(address);
  const [a, b, c] = r.path;
  const q = (k: string): string | undefined => r.q.get(k) ?? undefined;
  if (a === undefined) {
    const p = homeParams(B, { order: q('order'), open: q('open') });
    const m = homeMeta(p);
    return { canon: homeCanon(p), title: m.title, up: m.up };
  }
  if (a === 'axes') {
    const p = axesParams(b, c);
    const m = axesMeta(p);
    return { canon: axesCanon(p), title: m.title, up: m.up };
  }
  if (a === 'side') {
    const p = sideParams(B, b, c, q('back'));
    const m = sideMeta(B, p);
    return { canon: sideCanon(p), title: m.title, up: m.up };
  }
  if (a === 'not-run') {
    const p = notRunParams(B, b, q('s'));
    const m = notRunMeta(B, p);
    return { canon: notRunCanon(p), title: m.title, up: m.up };
  }
  if (a === 'm') {
    const m = modelMeta(B, { id: b ?? '' });
    return { canon: address, title: m.title, up: m.up };
  }
  return null;
}

const OURS = /^\/(\?|$|axes|side|not-run|m\/)/;

describe('every address of these views, as the old app titled it', () => {
  const list = Object.entries(TITLES).filter(([a]) => OURS.test(a));
  it('covers the five views', () => {
    for (const view of [/^\/(\?|$)/, /^\/axes\//, /^\/side/, /^\/not-run/, /^\/m\//])
      expect(list.filter(([a]) => view.test(a)).length, String(view)).toBeGreaterThan(1);
  });
  for (const [address, title] of list) {
    it(address, () => {
      const r = read(address);
      expect(r).not.toBeNull();
      expect(r?.canon).toBe(address);
      expect(`${r?.title}, Inference Proofs`).toBe(title);
    });
  }
});

describe('an address written another way', () => {
  const REWRITES: [string, string][] = [
    ['/?order=nope', '/'],
    ['/?order=board', '/'],
    ['/?open=nope', '/'],
    ['/?hand=flashprove', '/'],
    ['/axes', '/axes/size/proving'],
    ['/axes/proving/proving', '/axes/size/proving'],
    ['/axes/nope/nope', '/axes/size/proving'],
    ['/axes/proof', '/axes/proof/proving'],
    ['/side/nobody', '/side'],
    ['/side/flashprove/flashprove', '/side/flashprove'],
    ['/side?back=2', '/side'],
    ['/side/-/-', '/side'],
    ['/side/nobody/sash', '/side/-/sash'],
    ['/not-run/nope', '/not-run'],
    ['/not-run?s=ezkl', '/not-run/licence?s=ezkl'],
    ['/not-run/a-different-statement?s=ezkl', '/not-run/licence?s=ezkl'],
    ['/not-run/licence?s=nobody', '/not-run/licence'],
  ];
  for (const [from, to] of REWRITES)
    it(from, () => {
      expect(read(from)?.canon).toBe(to);
    });
});

describe('the way back', () => {
  it('the home: none, or the hand put away in the order shown', () => {
    expect(read('/')?.up).toBeNull();
    expect(read('/?order=size')?.up).toBeNull();
    expect(read('/?open=llama-4-maverick')?.up).toBe('/');
    expect(read('/?order=verify&open=llama-4-maverick')?.up).toBe('/?order=verify');
  });
  it('the axes, side by side, a model, the systems not run: Provers', () => {
    for (const a of [
      '/axes/size/proving',
      '/side',
      '/side/flashprove/sash?back=1',
      '/m/gpt-2',
      '/m/nobody',
      '/not-run',
    ])
      expect(read(a)?.up, a).toBe('/');
    expect(read('/not-run/licence')?.up).toBe('/');
  });
  it('a system drawn: put back, to the list it was drawn from when that is the address before', () => {
    expect(read('/not-run/licence?s=ezkl')?.up).toBe('/not-run/licence');
    const p = notRunParams(B, 'licence', 'ezkl');
    expect(putBack(p, '/not-run')).toBe('/not-run');
    expect(putBack(p, '/not-run/licence')).toBe('/not-run/licence');
    expect(putBack(p, '/not-run/a-different-statement')).toBe('/not-run/a-different-statement');
    expect(putBack(p, '/not-run/licence?s=jstprove')).toBe('/not-run/licence');
    expect(putBack(p, '/')).toBe('/not-run/licence');
    expect(putBack(p, null)).toBe('/not-run/licence');
    expect(putBack(notRunParams(B, undefined, undefined), '/m/gpt-2')).toBe('/not-run');
  });
});

describe('the finder', () => {
  it('holds the three layouts and each measure by model', () => {
    expect(finder({ board: B })).toEqual([
      { label: 'Provers', kind: 'place', href: '/', keys: 'by model ladder' },
      { label: 'Plot', kind: 'place', href: '/axes/size/proving', sub: 'Compare', keys: 'chart scatter axes' },
      { label: 'Versus', kind: 'place', href: '/side', sub: 'Compare', keys: 'compare side by side' },
      {
        label: 'Proving vs serving by model',
        kind: 'place',
        href: '/axes/size/proving',
        sub: 'Plot',
        keys: 'Proving cost vs. serving model size',
      },
      {
        label: 'Cost vs serving by model',
        kind: 'place',
        href: '/axes/size/total',
        sub: 'Plot',
        keys: 'Generating and proving cost vs. serving model size',
      },
      {
        label: 'Proof size by model',
        kind: 'place',
        href: '/axes/size/proof',
        sub: 'Plot',
        keys: 'Proof size per reply (MB) model size',
      },
      {
        label: 'Verify time by model',
        kind: 'place',
        href: '/axes/size/verify',
        sub: 'Plot',
        keys: 'Verification time per reply (s) model size',
      },
      {
        label: 'Token match by model',
        kind: 'place',
        href: '/axes/size/fidelity',
        sub: 'Plot',
        keys: 'Reply tokens matching the original model (%) model size',
      },
    ]);
  });
});

describe('the addresses written for the prerender', () => {
  const list = addresses(B);
  /* a system added to the data adds addresses: the list is not held to the titles recorded from the old app */
  it('are each canonical and written once', () => {
    expect(new Set(list).size).toBe(list.length);
    for (const a of list) expect(read(a)?.canon, a).toBe(a);
  });
});
