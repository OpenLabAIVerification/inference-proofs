/* The Provers views as the frame knows them: what each reads of its
   address, the address written one way, its title and its way back, its entries in the finder, and every address it
   writes (for the prerender).

   Addresses: / (?order=size|verify, ?open=<model>), /axes/<x>/<y>, /side[/<a>[/<b>]] ('-' for a place left empty,
   ?back=1), /not-run[/<reason>] (?s=<system>), /m/<model>. */
import { href, slug } from '../../app/addr';
import type { Board } from '../../app/board';
import { COMPARE_HREF, type FinderEntry, type Meta } from '../../app/views';

/* ---------- the home: the provers by model ---------- */
export const ORDERS = ['board', 'size', 'verify'] as const;
export type Order = (typeof ORDERS)[number];
const isOrder = (o: string | undefined): o is Order => ORDERS.some((x) => x === o);
export type HomeParams = { order: Order; open: string | null };
export function homeParams(b: Board, q: { order?: string | undefined; open?: string | undefined }): HomeParams {
  return { order: isOrder(q.order) ? q.order : 'board', open: q.open && b.rung(q.open) ? q.open : null };
}
/* the home's address for an order and a hand open: the order of the board is no query */
export const homeHref = (order: Order, open: string | null): string =>
  href('', { order: order === 'board' ? null : order, open });
export const homeCanon = (p: HomeParams): string => homeHref(p.order, p.open);
/* the home's h1, and its title */
export const HOME_H1 = 'Proved inference by model';
export const homeMeta = (p: HomeParams): Meta => ({
  title: HOME_H1,
  description: '',
  place: 'provers',
  up: p.open ? homeHref(p.order, null) : null,
});

/* ---------- on two axes ---------- */
/* the proving multiple first: the default axis, the one a row is ranked by (STANDARD.md §9) */
export const YS = ['proving', 'total', 'proof', 'verify', 'fidelity'] as const;
export const XS = ['size', 'proving', 'total', 'proof', 'verify', 'fidelity'] as const;
export type Measure = (typeof XS)[number];
export type YMeasure = (typeof YS)[number];
/* a measure's name and its caption */
export const MEASURE_NAME: Record<Measure, string> = {
  size: 'Model',
  total: 'Cost vs serving',
  proving: 'Proving vs serving',
  proof: 'Proof size',
  verify: 'Verify time',
  fidelity: 'Token match',
};
const MEASURE_CAP: Record<YMeasure, string> = {
  total: 'Generating and proving cost vs. serving',
  proving: 'Proving cost vs. serving',
  proof: 'Proof size per reply (MB)',
  verify: 'Verification time per reply (s)',
  fidelity: 'Reply tokens matching the original model (%)',
};
const isY = (m: string | undefined): m is YMeasure => YS.some((x) => x === m);
const isX = (m: string | undefined): m is Measure => XS.some((x) => x === m);
export type AxesParams = { x: Measure; y: YMeasure };
export function axesParams(x: string | undefined, y: string | undefined): AxesParams {
  const py = isY(y) ? y : 'proving';
  let px: Measure = isX(x) ? x : 'size';
  if (px === py) px = 'size';
  return { x: px, y: py };
}
export const axesCanon = (p: AxesParams): string => href(`axes/${p.x}/${p.y}`);

export const axesMeta = (p: AxesParams): Meta => ({
  title: `${MEASURE_NAME[p.y]} by ${MEASURE_NAME[p.x].toLowerCase()}`,
  description: '',
  place: 'compare',
  up: '/',
});

/* ---------- side by side ---------- */
export type SideParams = { a: string | null; b: string | null; back: boolean };
export function sideParams(
  b: Board,
  a: string | undefined,
  bb: string | undefined,
  back: string | undefined,
): SideParams {
  const ok = (id: string | undefined): string | null => (id && b.system(id) ? id : null);
  const pa = ok(a);
  let pb = ok(bb);
  if (pa && pa === pb) pb = null;
  return { a: pa, b: pb, back: back === '1' };
}
const sidePath = (a: string | null, b: string | null): string =>
  `side${a || b ? `/${a || '-'}` : ''}${b ? `/${b}` : ''}`;
export const sideHref = (a: string | null, b: string | null, back: boolean): string =>
  href(sidePath(a, b), { back: back ? 1 : null });
export const sideCanon = (p: SideParams): string => sideHref(p.a, p.b, p.back);
export function sideMeta(b: Board, p: SideParams): Meta {
  const sa = p.a ? b.system(p.a) : null;
  const sb = p.b ? b.system(p.b) : null;
  return {
    title: sa && sb ? `${sa.name} vs ${sb.name}` : 'Compare',
    description: '',
    place: 'compare',
    up: '/',
  };
}

/* ---------- the systems not run ---------- */
export type NotRunParams = { reason: string | null; s: string | null };
export function notRunParams(b: Board, r: string | undefined, s: string | undefined): NotRunParams {
  const n = s ? b.notRun.find((x) => x.id === s) : undefined;
  /* a system drawn is under its own reason, whatever the address says */
  if (n) return { reason: slug(n.reason), s: n.id };
  return { reason: r && b.notRun.some((x) => slug(x.reason) === r) ? r : null, s: null };
}
export const notRunHref = (reason: string | null, s: string | null = null): string =>
  href(`not-run${reason ? `/${reason}` : ''}`, { s });
export const notRunCanon = (p: NotRunParams): string => notRunHref(p.reason, p.s);
/* Put back: to the list the system was drawn from, when that is the address before (prev, App.prev), else its reason */
export function putBack(p: NotRunParams, prev: string | null): string {
  return prev && /^\/not-run(\/|\?|$)/.test(prev) && !/[?&]s=/.test(prev) ? prev : notRunHref(p.reason);
}
export function notRunMeta(b: Board, p: NotRunParams): Meta {
  const n = p.s ? b.notRun.find((x) => x.id === p.s) : undefined;
  return {
    title: n ? `${n.name}, not run` : 'Systems not run',
    description: '',
    place: 'provers',
    /* with a system drawn, the way back is Put back: the view's Esc gives it with the address it came from (prev) */
    up: p.s ? putBack(p, null) : '/',
  };
}

/* ---------- a model ---------- */
export type ModelParams = { id: string };
export function modelMeta(b: Board, p: ModelParams): Meta {
  const r = b.rung(p.id);
  return { title: r ? r.model : 'Model not found', description: '', place: 'provers', up: '/' };
}

/* ---------- the finder's entries of Provers and Compare: the ladder, the plot, versus, and each measure going up by
   model size ---------- */
export function finder(_d: { board: Board }): FinderEntry[] {
  const out: FinderEntry[] = [
    { label: 'Provers', kind: 'place', href: '/', keys: 'by model ladder' },
    { label: 'Plot', kind: 'place', href: COMPARE_HREF, sub: 'Compare', keys: 'chart scatter axes' },
    { label: 'Versus', kind: 'place', href: '/side', sub: 'Compare', keys: 'compare side by side' },
  ];
  for (const k of YS)
    out.push({
      label: `${MEASURE_NAME[k]} by model`,
      kind: 'place',
      href: axesCanon({ x: 'size', y: k }),
      sub: 'Plot',
      keys: `${MEASURE_CAP[k]} model size`,
    });
  return out;
}

/* ---------- every address of these views, as they write them, for the prerender (a query is drawn in the browser) ---------- */
export function addresses(b: Board): string[] {
  const out = ['/'];
  for (const y of YS) for (const x of XS) if (x !== y) out.push(axesCanon({ x, y }));
  const ids = b.systems.map((s) => s.id);
  out.push(sideCanon({ a: null, b: null, back: false }));
  for (const a of ids) {
    out.push(sideCanon({ a, b: null, back: false }));
    out.push(sideCanon({ a: null, b: a, back: false }));
    for (const c of ids) if (c !== a) out.push(sideCanon({ a, b: c, back: false }));
  }
  out.push('/not-run');
  for (const r of new Set(b.notRun.map((n) => slug(n.reason)))) out.push(notRunCanon({ reason: r, s: null }));
  for (const r of b.rungs) out.push(href(['m', r.id]));
  return out;
}
