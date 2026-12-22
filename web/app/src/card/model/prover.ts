/* What a prover's card prints on each side, read from the record: the words, the figures and the sizes they are set
   at. The faces (card/faces) lay it out. */
import { cardFmt } from '../../lib/format';
import { em } from '../../lib/measure';
import { formatted, type Sentence, sentence } from './figure';
import { line, type NameFit, nameSize, SMALL } from './fit';
import { causeOf, checkInk, checkName, checksHead, gradeInk, noBase, perProof, pinLine, ranOn, rungOf } from './read';
import { type FigRow, figRow } from './row';
import { checkWords, END, type Standing, standing } from './standing';
import type { Size, Sys, World } from './types';

/* a name set to fit the head of a side: front 13.4 (6.2 on two lines), back 9.2 (4.3) */
export type FittedName = { text: string; fit: NameFit };
export const frontName = (text: string): FittedName => ({ text, fit: nameSize(text, 13.4, 88.8, 6.2) });
export const backName = (text: string): FittedName => ({ text, fit: nameSize(text, 9.2, 88.8, 4.3) });

/* a prover that passed and lacks a required figure names it at the end of the publisher's line (STANDARD.md §4.1). A
   ranked one prints no place there: the cards of a model run from first to last */
export type Lacks = { long: string; short: string };
function lacksOf(st: Standing): Lacks | null {
  if (!st.lacks) return null;
  const words = `${st.lacks.figure} missing`;
  return { long: line(words, 800, 0.035) * SMALL.hand <= END ? words : 'not ranked', short: 'not ranked' };
}
/* Who publishes it, under its name: an organisation's mark (a file the site serves, drawn in the card's ink) with its
   name heard, or one person's GitHub account beside GitHub's mark */
export type Publisher =
  | { kind: 'organisation'; name: string; mark: string | null }
  | { kind: 'person'; name: string; handle: string };
export function publisher(w: World, s: Sys): Publisher | null {
  const p = w.view?.systems[s.id]?.publisher;
  if (!p) return null;
  return p.kind === 'person' && p.handle
    ? { kind: 'person', name: p.name, handle: p.handle }
    : { kind: 'organisation', name: p.name, mark: p.mark ?? null };
}
/* what an earlier version says of itself, on its card and to a screen reader */
export const replacedBy = (v: { name: string }): string => `Replaced by ${v.name}`;
type CriterionRow = { id: string; name: string; grade: string; ink: string };
export type ProverFrontView = {
  name: FittedName;
  publisher: Publisher | null;
  standing: Standing;
  on: string;
  lacks: Lacks | null;
  proving: Sentence;
  figs: FigRow;
  criteria: CriterionRow[];
  /* on an earlier version, the words that lead to the current one, at the end of the imprint (STANDARD.md §9) */
  newer: string | null;
  commit: string;
};
export function proverFront(w: World, s: Sys, size: Size): ProverFrontView {
  const st = standing(s);
  const texts = [
    formatted(s.proof_bytes, cardFmt.mb),
    formatted(s.verify_s, cardFmt.s),
    formatted(s.fidelity.percent, cardFmt.pct),
  ] as const;
  return {
    name: frontName(s.name),
    publisher: publisher(w, s),
    standing: st,
    on: ranOn(w, s),
    lacks: lacksOf(st),
    /* the lead (STANDARD.md §4.2 #5): the proving part alone against serving, in held GPU-seconds over held GPU-seconds */
    proving: sentence({
      before: 'Proving',
      figure: s.proving_x,
      after: 'vs serving',
      max: 26.5,
      cause: causeOf(s.proving_x, noBase(rungOf(w, s))),
      note: perProof(s),
      noun: 'Proving vs serving',
    }),
    /* a figure missing says so in its place; why is on the prover's page */
    figs: figRow(
      [
        { k: 'size', part: 'proof-size', label: 'Proof size', text: texts[0] },
        { k: 'verify', part: 'verify-time', label: 'Verify time', text: texts[1] },
        { k: 'fid', part: 'fidelity', label: 'Token match', text: texts[2] },
      ],
      24,
      size,
    ),
    /* a grade resting on our reading says so on the system page, with its quotes (STANDARD.md §8.1) */
    criteria: s.criteria.map((c) => ({ id: c.id, name: c.name, grade: c.grade, ink: gradeInk(c) })),
    newer: s.newer ? replacedBy(s.newer) : null,
    commit: s.commit.slice(0, 7),
  };
}

/* the room beside the chip on the back's head, in hundredths of the card */
const PIN_ROOM = 66;
type CheckRow = { id: string; name: string; long: string; short: string; ink: string };
export type ProverBackView = {
  name: FittedName;
  standing: Standing;
  on: string;
  total: Sentence;
  figs: FigRow;
  checks: { head: string; rows: CheckRow[] };
  /* the line on a changed pin, at the size that holds it beside the chip */
  pin: { text: string; size: number } | null;
  repo: string;
  commit: string;
};
export function proverBack(w: World, s: Sys, size: Size): ProverBackView {
  const rp = s.replies_per_proof;
  const texts = [rp == null ? null : String(rp), formatted(s.once.seconds, cardFmt.gpus)] as const;
  const words = checkWords(s);
  const pin = pinLine(w, s);
  return {
    name: backName(s.name),
    standing: standing(s),
    on: ranOn(w, s),
    /* generating and proving one reply against serving it (§4.2 #4), the figure the order rule ranks by (§9) */
    total: sentence({
      before: 'Generating and proving',
      figure: s.total_x,
      after: 'vs serving',
      max: 17,
      cause: causeOf(s.total_x, noBase(rungOf(w, s))),
      note: '',
      noun: 'Total vs serving',
    }),
    figs: figRow(
      [
        {
          k: 'rpp',
          part: 'replies-per-proof',
          label: rp === 1 ? 'Reply per proof' : 'Replies per proof',
          text: texts[0],
          missing: 'not stated',
        },
        { k: 'once', part: 'one-time', label: 'One-time work', text: texts[1] },
      ],
      38,
      size,
    ),
    checks: {
      head: checksHead(s),
      rows: s.checks.map((c) => {
        const [long, short] = words(c);
        return { id: c.id, name: checkName(c), long, short, ink: checkInk(c) };
      }),
    },
    pin: pin ? { text: pin, size: +(PIN_ROOM / (em(pin, 800) + pin.length * 0.02)).toFixed(2) } : null,
    repo: (s.repo ?? '').split('/').pop() ?? '',
    commit: s.commit.slice(0, 7),
  };
}
