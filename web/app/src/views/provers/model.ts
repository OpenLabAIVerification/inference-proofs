/* The Provers views' reading of the board, the parts that touch no DOM: the site's own words, the orders of a hand and
   the forms a hand takes on the table, the reasons of the systems not run. Every figure is read from the board; every
   sentence is the site's own string. */
import { parse } from '../../app/addr';
import type { Board, BoardSystem } from '../../app/board';
import { val } from '../../card/model';
import type { NotRun, Rung, System } from '../../data/ip';
import { cardFmt } from '../../lib/format';
import { HOME_H1, type Order } from './def';

/* the family of screens an address left belongs to: the home (''), the axes, side by side, the systems not run, a
   model, a prover; null for any other place, or the first drawing (no address left) */
const FAMS = ['', 'axes', 'side', 'not-run', 'm', 'p'] as const;
export type Fam = (typeof FAMS)[number];
export function famOf(from: string | null): Fam | null {
  if (from == null) return null;
  const p = parse(from).path[0] ?? '';
  return FAMS.find((f) => f === p) ?? null;
}

export const clamp = (a: number, x: number, b: number): number => Math.max(a, Math.min(b, x));

/* ---------- the site's own words (web/index.html, web/checks.html "Order" and "Systems not run") ---------- */
export const SITE = {
  h1: HOME_H1,
  /* web/learn.html: the site's own opening, whole, as the Learn hub prints it (VIEW.learn.lead) */
  lede: "Suppose an AI provider sends back a reply to your prompt. A proof of inference lets anyone check, without seeing the model's weights, that the reply really came from a model committed in advance.",
  notRun:
    'Systems not benchmarked here are grouped by the first exclusion rule that applies in their public documentation. Each card cites the source behind its classification.',
  reasons: [
    [
      'another kind of check',
      'Uses hardware enclaves, re-execution, a dispute game, or activation fingerprints instead of a cryptographic proof of inference.',
    ],
    [
      'a different statement',
      'Proves a different claim than our benchmark requires (that a committed model produced this exact greedy reply for this prompt).',
    ],
    [
      'no public verifier',
      'No public repository to pin, or no standalone verifier that checks a stored proof against an externally supplied model commitment.',
    ],
    [
      'licence',
      'No licence file at the repository root, or a licence that does not permit running benchmark evaluations.',
    ],
    [
      'no configuration at the request',
      'No documented setup proves a 512-token prompt and 512-token reply on any model in this benchmark.',
    ],
  ],
} as const;
export const notRunLede = (): string => SITE.notRun;

/* ---------- by model: the orders of a hand ---------- */
type OrderDef = {
  name: string;
  /* the value a hand is sorted by, or null for the board's own order */
  by: ((s: System) => number | null) | null;
  /* the figure a filed card shows on its strip */
  lead: ((s: System) => number | null) | null;
  fmt: (v: number) => string;
};
export const ORDER: Record<Order, OrderDef> = {
  board: { name: 'Rank', by: null, lead: (s) => val(s.proving_x), fmt: cardFmt.x },
  size: { name: 'Proof size', by: (s) => val(s.proof_bytes), lead: null, fmt: cardFmt.mb },
  verify: { name: 'Verify time', by: (s) => val(s.verify_s), lead: null, fmt: cardFmt.s },
};
/* the figure a filed card shows on its strip: the one its hand is ordered by (the position is read from the board, its
   figure is the lead) */
function leadOf(s: System, k: Order): string | null {
  const o = ORDER[k];
  const f = o.lead ?? o.by;
  const v = f ? f(s) : null;
  return v == null ? null : o.fmt(v);
}
function sorted(r: Rung, k: Order): System[] {
  const f = ORDER[k].by;
  if (!f) return r.systems.slice();
  return r.systems
    .map((s, i) => [s, i] as const)
    .sort((a, b) => {
      const x = f(a[0]);
      const y = f(b[0]);
      return Number(x == null) - Number(y == null) || (x ?? 0) - (y ?? 0) || a[1] - b[1];
    })
    .map((x) => x[0]);
}

/* ---------- by model: a hand laid on the table ----------
   The form of a hand follows the cards a row of the table holds (per, 1 to 5: 256 px cards on the widest page column,
   1536 px, are five). Only the browser knows per before the first paint (provers.css computes it from the table's
   width), so the markup carries a hand's form at each count and the CSS shows the one of the row. */
const PERS = [1, 2, 3, 4, 5] as const;
export type Per = (typeof PERS)[number];
export type Form =
  /* every card, on one line, or on two with as many across as keeps the rows even (across, else 0) */
  | { kind: 'flat'; across: number }
  /* a hand of more than two rows' worth: its first cards, then a pile of the others */
  | { kind: 'stacked'; shown: number; more: number }
  /* a stacked hand opened (?open=): every card filed in columns of strips */
  | { kind: 'filed'; rows: number; cols: number };
export function formOf(n: number, per: number, open: boolean): Form {
  if (n <= 2 * per) {
    const lines = Math.ceil(n / per);
    return { kind: 'flat', across: lines > 1 ? Math.ceil(n / lines) : 0 };
  }
  if (open) {
    const rows = Math.ceil(n / Math.min(per, n));
    return { kind: 'filed', rows, cols: Math.ceil(n / rows) };
  }
  const shown = Math.max(1, per - 1);
  return { kind: 'stacked', shown, more: n - shown };
}
export type HandCard = {
  s: BoardSystem;
  /* the figure on its strip when the hand is filed (a passed prover's), and the counts a row holds at which it is the
     last of its column, its head whole */
  lead: string | null;
  whole: Per[];
};
export type Hand = { n: number; cards: HandCard[]; forms: { per: Per; form: Form }[] };
export function handOf(b: Board, r: Rung, order: Order, open: boolean): Hand {
  const list = sorted(r, order)
    .map((s) => b.system(s.id))
    .filter((s): s is BoardSystem => !!s);
  const n = list.length;
  const forms = PERS.map((per) => ({ per, form: formOf(n, per, open) }));
  const cards = list.map((s, i) => ({
    s,
    lead: s.passed ? leadOf(s, order) : null,
    whole: forms.flatMap(({ per, form }) =>
      form.kind === 'filed' && (i % form.rows === form.rows - 1 || i === n - 1) ? [per] : [],
    ),
  }));
  return { n, cards, forms };
}
/* the most cards a row can hold for a hand to be stacked (provers.css --provers-smax, on the model) */
export const stackMax = (h: Hand): string => `${Math.floor((h.n - 1) / 2)}px`;
/* the custom properties of a hand at each count (provers.css): its strips and columns when filed, and its width in cards
   across on two lines */
export function handVars(h: Hand): Record<`--${string}`, number> {
  const out: Record<`--${string}`, number> = {};
  for (const { per, form } of h.forms) {
    out[`--provers-rows${per}`] = form.kind === 'filed' ? form.rows : 1;
    out[`--provers-cols${per}`] = form.kind === 'filed' ? form.cols : 1;
    if (form.kind === 'flat' && form.across) out[`--provers-a${per}`] = form.across;
  }
  return out;
}
/* the hands of two to five cards the board holds: the table's card steps down to keep one on a row (provers.css) */
export function handSizes(rungs: readonly Rung[]): Record<`--${string}`, number> {
  const out: Record<`--${string}`, number> = {};
  for (const r of rungs) if (r.systems.length > 1 && r.systems.length <= 5) out[`--provers-h${r.systems.length}`] = 1;
  return out;
}

/* the gap between two cards of the table */
export const GAP = 16;
/* the cards a row of the table holds, its width W and a card's width cw */
export const perRow = (W: number, cw: number): number => Math.max(1, Math.floor((W + GAP) / (cw + GAP)));
/* the strip a filed card shows: a quarter of the card */
const peekOf = (cw: number): number => Math.round(cw * (cw > 330 ? 0.254 : 0.268));
/* the card of a filed hand the pointer draws out: the column under it, then the strip (x and y from the hand's corner) */
export function raisedAt(o: { x: number; y: number; cw: number; rows: number; ids: readonly string[] }): string | null {
  const { ids, rows } = o;
  const col = clamp(0, Math.floor(o.x / (o.cw + GAP)), Math.ceil(ids.length / rows) - 1);
  const inCol = Math.min(rows, ids.length - col * rows);
  return ids[col * rows + clamp(0, Math.floor(o.y / peekOf(o.cw)), inCol - 1)] ?? null;
}

/* ---------- the systems not run: their reasons, in the site's order, then any other the board holds ---------- */
export function reasons(notRun: readonly NotRun[]): { reason: string; def: string; list: NotRun[] }[] {
  const by = new Map<string, NotRun[]>();
  for (const n of notRun) by.set(n.reason, [...(by.get(n.reason) ?? []), n]);
  const known = SITE.reasons.filter(([k]) => by.has(k));
  const rest = [...by.keys()].filter((k) => !SITE.reasons.some((r) => r[0] === k)).map((k) => [k, ''] as const);
  return [...known, ...rest].map(([reason, def]) => ({ reason, def, list: by.get(reason) ?? [] }));
}
