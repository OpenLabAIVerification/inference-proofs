/* What a model's card prints on each side: how much serving one reply takes, the provers run on it, its copies. */
import type { Rung, System } from '../../data/ip';
import { cardFmt, params, plural } from '../../lib/format';
import { em } from '../../lib/measure';
import { fill, leadSize, nilSize, SHEET } from './fit';
import { backName, type FittedName, frontName } from './prover';
import { COPIES, type Copy, causeOf, copies, NIL, shortModel, splitUnit, val } from './read';

/* a model's hand, by standing, as many as the sheet holds: a heading a standing takes a line, the rest is counted.
   Ranked provers first by position, then the passed ones that are incomplete, then the rest, then the earlier
   versions (STANDARD.md §9). */
function tier(s: System): number {
  if (s.newer) return 3;
  if (s.position != null) return 0;
  return s.passed ? 1 : 2;
}
function modelHand(r: Rung): { n: number; p: number; shown: System[]; lines: number } {
  const n = r.systems.length;
  const p = r.systems.filter((s) => s.passed).length;
  const order = [...r.systems].sort(
    (a, b) => tier(a) - tier(b) || (a.position ?? 1e9) - (b.position ?? 1e9) || a.name.localeCompare(b.name),
  );
  const all = new Set(order.map((s) => s.standing)).size + n;
  if (all <= 6) return { n, p, shown: order, lines: all };
  /* six lines: a line is kept for "and N more" */
  const shown: System[] = [];
  let lines = 1;
  let last: string | null = null;
  for (const s of order) {
    const need = (s.standing !== last ? 1 : 0) + 1;
    if (lines + need > 6) break;
    lines += need;
    last = s.standing;
    shown.push(s);
  }
  return { n, p, shown, lines };
}
/* the standard copies stand under a short hand, on the front; under a long one they go to the other side */
function copiesFront(r: Rung, hand: { lines: number }): Copy[] {
  const c = copies(r);
  return c.length && hand.lines + c.length + 1 <= 8 ? c : [];
}

/* the lead of a side: a numeral and its unit at a fitted size, or the words where it would stand; `fit` is the size that
   holds its small line (the cause, or what the numeral counts) on one line */
export type ServingLead =
  | { at: 'nil'; label: string; words: string; size: number; cause: string; fit: number }
  | { at: 'figure'; label: string; numeral: string; unit: string; size: number; after: string; fit: number };
type ListRow = { id: string; name: string; value: string; nil: boolean };
export type ListGroup = { word: string; rows: ListRow[] };

type ModelFrontView = {
  kind: string;
  name: FittedName;
  params: string;
  count: string;
  lead: ServingLead;
  /* the provers by standing, then how many more there are, then the copies */
  groups: ListGroup[];
  more: string | null;
  copies: ListGroup | null;
};
export function modelFront(r: Rung): ModelFrontView {
  const sv = r.serving;
  const g = val(sv.seconds);
  const hand = modelHand(r);
  const { n, p, shown } = hand;
  let lead: ServingLead;
  if (g == null) {
    /* the front has no line under its numeral: the cause follows the label */
    const label = 'Serving one reply';
    const cause = causeOf(sv.seconds, sv.cause);
    lead = { at: 'nil', label, words: NIL, size: nilSize(NIL, 15), cause, fit: fill(`${label}: ${cause}`, SHEET) };
  } else {
    const [numeral, unit] = splitUnit(cardFmt.gpus(g));
    const fit = leadSize(numeral, 28, 0.2 + em(unit) * 0.44);
    lead = { at: 'figure', label: 'Serving one reply', numeral, unit, size: fit, after: '', fit: 0 };
  }
  const row = (s: System): ListRow => {
    const x = val(s.proving_x);
    return { id: s.id, name: s.name, value: x == null ? NIL : cardFmt.x(x), nil: x == null };
  };
  /* the provers under their standing's word (Passed, Incomplete, Not passed...), in the order they are shown */
  const words = [...new Set(shown.map((s) => s.standing))];
  const groups: ListGroup[] = words.map((word) => ({ word, rows: shown.filter((s) => s.standing === word).map(row) }));
  const cp = copiesFront(r, hand).map((c) => ({ id: c.id, name: c.name, value: cardFmt.pct(c.percent), nil: false }));
  return {
    kind: `Model, ${r.publisher || ''}`,
    name: frontName(shortModel(r.model)),
    params: `${params(r.parameters_total)} parameters`,
    count: n ? `${plural(n, 'prover')}, ${p} passed` : 'No provers yet',
    lead,
    groups: groups.filter((x) => x.rows.length),
    more: n > shown.length ? `and ${n - shown.length} more` : null,
    copies: cp.length ? { word: COPIES, rows: cp } : null,
  };
}

/* a row of the back: a name and its value */
type RowValue = { at: 'nil'; words: string } | { at: 'figure'; numeral: string; unit: string };
export type ServingRow = { k: string; value: RowValue };
/* the back: the rows of serving, then the copies (those not on the front), or the model's full name */
type ModelBackView = {
  name: FittedName;
  line: string;
  lead: ServingLead;
  rows: ServingRow[];
  copies: ServingRow[];
  model: string;
};
export function modelBack(r: Rung): ModelBackView {
  const sv = r.serving;
  const tps = val(sv.tokens_per_s);
  let lead: ServingLead;
  if (tps == null) {
    const cause = causeOf(sv.tokens_per_s, sv.cause);
    const fit = cause ? fill(cause, SHEET) : 0;
    lead = { at: 'nil', label: 'Serving throughput', words: NIL, size: nilSize(NIL, 9.2), cause, fit };
  } else {
    const numeral = cardFmt.rate(tps);
    const on = sv.gpus ? `, on ${sv.gpus} × ${sv.gpu_model}` : '';
    const after = `tokens per GPU-second${on}`;
    const size = leadSize(numeral, 17, 0);
    lead = { at: 'figure', label: 'Serving throughput', numeral, unit: '', size, after, fit: fill(after, SHEET) };
  }
  const figure = (x: number | null, f: (x: number) => string): RowValue => {
    if (x == null) return { at: 'nil', words: NIL };
    const [numeral, unit] = splitUnit(f(x));
    return { at: 'figure', numeral, unit };
  };
  const rows: ServingRow[] = [];
  if (sv.concurrency) rows.push({ k: 'Concurrent requests', value: figure(sv.concurrency, String) });
  if (r.parameters_active) rows.push({ k: 'Active parameters', value: figure(r.parameters_active, params) });
  const front = copiesFront(r, modelHand(r)).length > 0;
  return {
    name: backName(shortModel(r.model)),
    line: `${params(r.parameters_total)} parameters, ${r.publisher || ''}`,
    lead,
    rows,
    copies: front ? [] : copies(r).map((c) => ({ k: c.name, value: figure(c.percent, cardFmt.pct) })),
    model: r.model,
  };
}
