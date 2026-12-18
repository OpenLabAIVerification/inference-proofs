/* The record, read as a card reads it: every word a card prints that is not a fitted size, as pure functions of the
   data. Every figure is read or computed from the record passed in; one quantity keeps one unit on every card. */
import type { Check, Criterion, Figure, IP, NotRun, Rung } from '../../data/ip';
import { plural } from '../../lib/format';
import type { Sys, World } from './types';

/* ---------- the five questions, each put so that Met is its yes ---------- */
/* Two of the stored questions read the other way round ("Could a fake reply pass verification? Partly met"): the
   system page and Learn print them so (a card prints no question since 2026-12-10). The record stays as it is read. */
export const ASKS: Readonly<Record<string, string>> = {
  unforgeable: 'Are fake replies ruled out?',
  no_trusted_party: 'Does checking work without a trusted setup or party?',
};
export const ask = (c: Pick<Criterion, 'id' | 'ask'>): string => ASKS[c.id] ?? c.ask;
/* the board with the two questions changed, for a view that prints the stored questions (IP.criteria_asks, c.ask) */
export function withAsks(ip: IP): IP {
  const changed = Object.entries(ASKS).filter(([k]) => k in ip.criteria_asks);
  return {
    ...ip,
    criteria_asks: { ...ip.criteria_asks, ...Object.fromEntries(changed) },
    rungs: ip.rungs.map((r) => ({
      ...r,
      systems: r.systems.map((s) => ({ ...s, criteria: s.criteria.map((c) => ({ ...c, ask: ask(c) })) })),
    })),
  };
}

/* ---------- figures and names ---------- */
export function val(o: Figure | number | null | undefined): number | null {
  if (o == null) return null;
  return typeof o === 'number' ? o : o.v;
}
/* a figure missing, in the card's words; its cause follows where the card has room for it (causeOf) */
export const NIL = 'not measured';
export const shortModel = (m: string): string => m.split(' ').slice(0, 3).join(' ');
/* a figure's numeral and its unit: '18.78 MB' is ['18.78', 'MB'] */
export function splitUnit(t: string): [string, string] {
  const i = t.lastIndexOf(' ');
  return i < 0 ? [t, ''] : [t.slice(0, i), t.slice(i + 1)];
}

export function rungOf(w: World, s: Sys): Rung | null {
  if (s.rungRef) return s.rungRef;
  return w.ip.rungs.find((r) => r.systems.includes(s)) ?? w.ip.rungs.find((r) => r.id === s.rung) ?? null;
}
/* 'Llama 4 Maverick': the model a prover ran on, as its card prints it (the label says "on") */
export const ranOn = (w: World, s: Sys): string => {
  const r = rungOf(w, s);
  return r ? shortModel(r.model) : s.rung;
};

/* one ink a model, by its place on the ladder; none is a state ink */
export const INKS = ['#9a7bff', '#ff62b0', '#3ed3f5', '#c9f23a', '#5b7bff'] as const;
const NO_INK = '#c9ccd6';
export function ink(w: World, r: Pick<Rung, 'id'> | null): string {
  if (!r) return NO_INK;
  const at = w.ip.rungs.findIndex((x) => x.id === r.id);
  const i = at < 0 ? [...r.id].reduce((a, c) => a + c.charCodeAt(0), 0) : at;
  return INKS[i % INKS.length] ?? INKS[0];
}

/* a grade that rests on our reading of the publisher's words, not on a sentence that says it */
export function reading(w: World, s: Sys | string, cid: string): boolean {
  const id = typeof s === 'string' ? s : s.id;
  const rid = typeof s === 'string' ? null : s.rung || s.rungRef?.id || null;
  for (const r of w.view?.rungs ?? []) {
    if (rid && r.id !== rid) continue;
    const g = r.rows.find((x) => x.system === id)?.glyph.find((x) => x.id === cid);
    if (g) return !!g.reading;
  }
  return false;
}

/* the model's standard copies that have a measured share of same tokens, most bits first */
export type Copy = { id: string; bits: number; name: string; percent: number };
export function copies(r: Pick<Rung, 'fidelity_copies'> | null): Copy[] {
  const out: Copy[] = [];
  for (const c of r?.fidelity_copies ?? []) {
    const m = /^q(\d+)_/.exec(c.id);
    if (m?.[1] !== undefined && c.percent != null)
      out.push({ id: c.id, bits: +m[1], name: `${m[1]}-bit copy`, percent: c.percent });
  }
  return out.sort((a, b) => b.bits - a.bits);
}
export const COPIES = 'Token match vs. original';

/* ---------- grades and checks ---------- */
/* the criterion is Fidelity; the check says it is a check */
export const checkName = (c: Pick<Check, 'id' | 'name'>): string => (c.id === 'fidelity' ? 'Fidelity check' : c.name);
/* a check neither passed nor failed */
export const isOpen = (c: Pick<Check, 'state'>): boolean => c.state !== 'held' && c.state !== 'failed';

/* the classes of a grade's cell and of a check's cell */
export function gradeInk(c: Pick<Criterion, 'ink' | 'step' | 'grade'>): string {
  switch (c.ink) {
    case 'green':
      return 'is-green';
    case 'amber':
      return c.step === 'amber_lower' ? 'is-amber is-lower' : 'is-amber';
    case 'red':
      return c.grade === 'Not stated' ? 'is-red is-open' : 'is-red';
    default:
      return 'is-hollow';
  }
}
export function checkInk(c: Pick<Check, 'state'>): string {
  switch (c.state) {
    case 'held':
      return 'is-green';
    case 'failed':
      return 'is-red';
    default:
      return 'is-hollow';
  }
}
/* the head of the list of checks: whose they are, and how many are ours to run ("Our 6 checks, 4 not run yet") */
export function checksHead(s: Sys): string {
  const notRun = s.checks.filter((c) => isOpen(c) && c.cause === 'not run').length;
  return `${plural(s.checks.length, 'check')}${notRun ? ` (${notRun} not run yet)` : ''}`;
}

/* ---------- lines of a prover's card ---------- */
/* the line on a changed pin, when the site's view of the board is loaded */
export function pinLine(w: World, s: Sys): string | null {
  const pin = w.view?.systems[s.id]?.pin;
  if (!pin || pin.pull == null) return null;
  return `PR #${pin.pull}${pin.by_owner ? ', written by this project’s owner' : ''}${pin.merged ? '' : `, not merged by ${s.name}`}`;
}
/* why a multiple is missing: the model's serving baseline, when that is what is missing */
export const noBase = (r: Rung | null): string | null => (r && val(r.serving.seconds) == null ? r.serving.cause : null);
/* the cause printed after "not measured": the one the record names first (a model's serving baseline that is missing,
   which is what a multiple is divided by), else the figure's own reason in the site's words, else none */
export const causeOf = (f: Figure | null, first: string | null): string => first || f?.why || '';
export const perProof = (s: Sys): string =>
  s.replies_per_proof == null ? '' : `${plural(s.replies_per_proof, 'reply')} per proof`;
/* the imprint: the release, or the note's tag on a build that carries one (a preview) */
export const edition = (w: World): string => w.note?.tag || w.ip.release.id;

/* ---------- a system not run ---------- */
/* where a cited fact is: the repository, or the host; nothing for an address that does not parse */
function sourceOf(url: string): string {
  if (!URL.canParse(url)) return '';
  const u = new URL(url);
  const host = u.hostname.replace(/^www\./, '');
  const seg = u.pathname.split('/').filter(Boolean);
  return (host === 'github.com' || host === 'arxiv.org') && seg.length >= 2 ? `${host}/${seg[0]}/${seg[1]}` : host;
}
/* the cited fact of a system not run, in the site's words, and how dense a sentence it is */
type Density = 'dense' | 'plain' | 'brief';
export type Cited = { words: string; at: string; density: Density };
export function notRunSource(w: World, d: NotRun): Cited | null {
  const src = w.view?.not_run.find((n) => n.id === d.id)?.source;
  if (!src?.words) return null;
  const n = src.words.length;
  const density: Density = n > 150 ? 'dense' : 'plain';
  return { words: w.words(src.words), at: src.url ? sourceOf(src.url) : '', density: n <= 90 ? 'brief' : density };
}
