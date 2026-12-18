/* Criteria: each criterion as its row prints it (the grade it has, what each step still needs, the record's sentences
   when they were written for this record, what its evidence holds), the drawing under Fidelity's criterion, and the
   section's foot. The sentences are the site's markup (data/prover.json) with their slots filled from the record. */
import { slug as slugOf } from '../../app/addr';
import type { BoardSystem } from '../../app/board';
import type { CriterionWords } from '../../data/prover';
import type { Ctx, VGlyph } from './ctx';
import { count, short, sig } from './figures';
import { copyName } from './names';
import { esc } from './resolve';

/* the three steps of the track, from the lowest */
const STEPS: ReadonlyArray<readonly [string, string]> = [
  ['amber_lower', 'Partly met'],
  ['amber_upper', 'Mostly met'],
  ['green', 'Met'],
];
/* how many steps a criterion has reached */
const STEP_RANK: Readonly<Record<string, number>> = { amber_upper: 2, amber_lower: 1 };
export const stepRank = (c: { ink: string; step: string | null }): number =>
  c.ink === 'green' ? 3 : (STEP_RANK[c.step ?? ''] ?? 0);
/* the grades in their one order: the four of the scale, then the three that are off it */
export const SCALE: ReadonlyArray<readonly [string, string]> = [
  ['Met', 'is-green'],
  ['Mostly met', 'is-amber'],
  ['Partly met', 'is-amber is-lower'],
  ['Not met', 'is-red'],
];
export const OFF_SCALE: ReadonlyArray<readonly [string, string]> = [
  ['Not stated', 'is-red is-open'],
  ['Failed', 'is-red'],
  ['Not decided', 'is-hollow'],
];
type CountKey = 'quotes' | 'forms' | 'visible' | 'notes' | 'docs';
const COUNTS: ReadonlyArray<readonly [CountKey, string]> = [
  ['quotes', 'Quotes'],
  ['forms', 'ZK scope'],
  ['visible', 'Visible items'],
  ['notes', 'Reading notes'],
  ['docs', 'Docs checked'],
];

/* a sentence of data/prover.json with its slots filled from the record; null when a slot has no record */
export function fill(
  text: string | null | undefined,
  ctx: Readonly<Record<string, string | number | null>>,
): string | null {
  let ok = true;
  const o = String(text ?? '').replace(/\{(\w+)\}/g, (_m, k: string) => {
    const v = ctx[k];
    if (v == null) {
      ok = false;
      return '';
    }
    return String(v);
  });
  return ok && o ? o : null;
}
/* x^-2 written with its exponent raised */
export const sup = (t: string): string =>
  esc(t).replace(/\^(-?)(\d+)/g, (_m, neg: string, d: string) => `<sup>${neg ? '−' : ''}${d}</sup>`);

/* one missing item: its number in the row (1, 2, …), the record's sentence for it (markup, or null when the board
   holds none), and who acts on it */
export type Missing = { n: number; text: string | null; by: string | null };
export type Step = { key: string; label: string; reached: boolean; items: Missing[] };
type Glyph = VGlyph;
type Items = NonNullable<Glyph['to_met']>[number]['items'];

export type CritView = {
  c: BoardSystem['criteria'][number];
  slug: string;
  g: Glyph | null;
  steps: Step[];
  missing: number;
  /* the track's name: each step reached, or how many items it misses */
  track: string;
  /* what the evidence holds, as one line (empty when nothing) */
  counts: string;
  /* who acts on every missing item, when one does and more than one is missing */
  oneWho: string | null;
  sentence: string;
  /* the record's list beside the steps: each line keyed by its name (a second line of a name by its rank) */
  kv: { key: string; k: string; v: string }[];
  /* the record's own words: what more it says, its evidence and why this grade */
  x: Pick<CriterionWords, 'extra' | 'evidence' | 'evidence_label' | 'why'> | null;
  /* the record the evidence is read from */
  from: string | null;
};

/* the words written for this record, or null when they were written for another (another step, another grade, other
   missing items) */
function wordsFor(c: Ctx, crit: BoardSystem['criteria'][number], g: Glyph | null, need: Items[]) {
  const x = c.d?.criteria?.rows.find((r) => r.id === crit.id) ?? null;
  if (!x || !g) return null;
  const same = (x.for_step ?? null) === (g.step ?? null) && x.for_grade === crit.grade;
  /* not decided: no step of the track has missing items, the words say what decides it */
  if (same && g.step == null) return x;
  return same && x.steps.every((t, i) => t.length === need[i]?.length) ? x : null;
}
function slotsOf(c: Ctx, g: Glyph | null, items: Items): Record<string, string | number | null> {
  const f = g?.facts ?? {};
  const exp = items.find((i) => i.need === 'exponent');
  const fit = items.find((i) => i.need === 'fitted');
  return {
    batch: c.s.replies_per_proof,
    fitted: fit?.k ?? null,
    floor: exp?.floor ?? null,
    term: exp?.terms && exp.terms.length === 1 ? (exp.terms[0] ?? null) : null,
    bound: f.expression ? sup(f.expression) : null,
    docs: g?.sources?.length ? g.sources.length : null,
    upper: f.upper ? sig(f.upper.value) : null,
    green: f.green ? sig(f.green.value) : null,
    mean: f.mean != null ? sig(f.mean) : null,
    commit: short(c.s.commit),
  };
}
function countsOf(g: Glyph | null, slots: Record<string, string | number | null>): string {
  if (!g) return '';
  const n: Record<CountKey, number> = {
    quotes: (g.quotes ?? []).length,
    forms: (g.forms ?? []).length,
    visible: (g.visible ?? []).length,
    notes: (g.read_facts ?? []).length,
    docs: (g.sources ?? []).length,
  };
  return COUNTS.filter(([k]) => n[k])
    .map(([k, w]) => `${fill(w, slots)} (${k === 'visible' && g.visible_at_least ? 'at least ' : ''}${n[k]})`)
    .join(' · ');
}

export function critView(c: Ctx, crit: BoardSystem['criteria'][number], ci: number): CritView {
  const g = c.row?.glyph.find((x) => x.id === crit.id) ?? null;
  const have = stepRank(crit);
  const need: Items[] = STEPS.map(([to]) => (g?.to_met ?? []).find((t) => t.to === to)?.items ?? []);
  const items = need.flat();
  const x = wordsFor(c, crit, g, need);
  const slots = slotsOf(c, g, items);
  const who = [...new Set(items.map((i) => i.by).filter((b): b is string => !!b))];
  const oneWho = who.length === 1 && items.length > 1 ? (who[0] ?? null) : null;
  let n = 0;
  const steps = STEPS.map(([key, label], i): Step => {
    const reached = have > i;
    const list = reached ? [] : (need[i] ?? []);
    return {
      key,
      label,
      reached,
      items: list.map((it, j) => ({
        n: ++n,
        text: x ? fill(x.steps[i]?.[j], slots) : null,
        by: it.by && !oneWho ? it.by : null,
      })),
    };
  });
  const seen = new Map<string, number>();
  const kv = (x?.kv ?? []).flatMap((q) => {
    const v = fill(q.v, slots);
    if (!v) return [];
    const k = (seen.get(q.k) ?? 0) + 1;
    seen.set(q.k, k);
    return [{ key: `${q.k}#${k}`, k: q.k, v }];
  });
  return {
    c: crit,
    slug: slugOf(crit.name),
    g,
    steps,
    missing: items.length,
    track: steps
      .map((st, i) => `${st.label}: ${st.reached ? 'reached' : `${need[i]?.length ?? 0} missing`}`)
      .join('. '),
    counts: countsOf(g, slots),
    oneWho,
    sentence: (x && fill(x.sentence, slots)) || (crit.reason ? esc(crit.reason) : ''),
    kv,
    x,
    from: c.row?.record ? `${c.row.record}/glyph/${ci}` : null,
  };
}

/* the drawing under Fidelity's criterion: each reply's top-token agreement at fresh positions, mean over the replies,
   the prover among the copies and the two thresholds, highest first (STANDARD.md §8.4) */
export type Bar = { key: string; kind: 'copy' | 'need' | 'me'; v: number; label: string; bar: boolean };
export function agreementBars(c: Ctx, g: VGlyph): { caption: string; max: number; bars: Bar[] } | null {
  const { s, vr } = c;
  const fid = vr?.fidelity;
  const f = g.facts ?? {};
  if (!fid?.controls || f.mean == null) return null;
  const bar = fid.bar?.control;
  const bars: Bar[] = fid.controls.flatMap((x) => {
    const v = f.controls?.[x.id]?.mean;
    return v != null && (x.kind === 'honest' || x.id === bar)
      ? [{ key: x.id, kind: 'copy' as const, v, label: copyName(x.id).replace(/^t/, 'T'), bar: x.id === bar }]
      : [];
  });
  if (f.green) bars.push({ key: 'green', kind: 'need', v: f.green.value, label: 'Met needs', bar: false });
  if (f.upper) bars.push({ key: 'upper', kind: 'need', v: f.upper.value, label: 'Mostly met needs', bar: false });
  bars.push({ key: 'me', kind: 'me', v: f.mean, label: s.name, bar: false });
  bars.sort((a, b) => b.v - a.v);
  return {
    caption: `top-token agreement at fresh positions, mean over replies${f.n ? `, n = ${count(f.n)} prompts` : ''}`,
    max: 100,
    bars,
  };
}

/* the foot: the replies accepted, of those asked, when the row holds them */
export function completeness(c: Ctx): string | null {
  const { row, vr } = c;
  if (!row || row.honest_accepted == null) return null;
  const asked = vr?.requests_per_session && row.sessions ? vr.requests_per_session * row.sessions.length : null;
  return `: ${count(row.honest_accepted)}${asked ? ` of ${count(asked)}` : ''} replies accepted, our `;
}
