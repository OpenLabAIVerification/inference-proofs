/* What a prover's card prints on each side, read from the record: the words, the figures and the sizes they are set
   at. The faces (card/faces) lay it out. */
import { fmt } from '../../lib/format';
import { formatted, type Sentence, sentence } from './figure';
import { type NameFit, nameSize } from './fit';
import { causeOf, checkInk, checkName, checksHead, gradeInk, noBase, perProof, pinLine, ranOn, rungOf } from './read';
import { type FigRow, figRow } from './row';
import { checkWords, type Standing, standing } from './standing';
import type { Size, Sys, World } from './types';

/* a name set to fit the head of a side: front 13.4 (6.2 on two lines), back 9.2 (4.3) */
export type FittedName = { text: string; fit: NameFit };
export const frontName = (text: string): FittedName => ({ text, fit: nameSize(text, 13.4, 88.8, 6.2) });
export const backName = (text: string): FittedName => ({ text, fit: nameSize(text, 9.2, 88.8, 4.3) });

/* a place among the ranked provers: the place in a black box, then of how many; an incomplete prover names the figure
   it lacks (STANDARD.md §4.1) */
export type Place = { word: string | null; long: string; short: string };
function place(st: Standing): Place | null {
  if (!st.rank) return null;
  return st.rank.at === 'placed'
    ? { word: st.rank.word, long: st.rank.long, short: st.rank.short }
    : { word: null, long: `${st.rank.figure} missing`, short: 'not ranked' };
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
type CriterionRow = { id: string; name: string; grade: string; ink: string };
export type ProverFrontView = {
  name: FittedName;
  publisher: Publisher | null;
  standing: Standing;
  on: string;
  place: Place | null;
  proving: Sentence;
  figs: FigRow;
  criteria: CriterionRow[];
  commit: string;
};
export function proverFront(w: World, s: Sys, size: Size): ProverFrontView {
  const st = standing(w, s);
  const texts = [
    formatted(s.proof_bytes, fmt.mb),
    formatted(s.verify_s, fmt.s),
    formatted(s.fidelity.percent, fmt.pct),
  ] as const;
  return {
    name: frontName(s.name),
    publisher: publisher(w, s),
    standing: st,
    on: ranOn(w, s),
    place: place(st),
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
    /* the share of same tokens holds no cause of its own in the record */
    figs: figRow(
      [
        { k: 'size', part: 'proof-size', label: 'Proof size', text: texts[0], cause: causeOf(s.proof_bytes, null) },
        { k: 'verify', part: 'verify-time', label: 'Verify time', text: texts[1], cause: causeOf(s.verify_s, null) },
        { k: 'fid', part: 'fidelity', label: 'Token match', text: texts[2], cause: '' },
      ],
      24,
      size,
    ),
    /* a grade resting on our reading says so on the system page, with its quotes (STANDARD.md §8.1) */
    criteria: s.criteria.map((c) => ({ id: c.id, name: c.name, grade: c.grade, ink: gradeInk(c) })),
    commit: s.commit.slice(0, 7),
  };
}

type CheckRow = { id: string; name: string; long: string; short: string; ink: string };
export type ProverBackView = {
  name: FittedName;
  standing: Standing;
  on: string;
  total: Sentence;
  figs: FigRow;
  checks: { head: string; rows: CheckRow[] };
  pin: string | null;
  repo: string;
  commit: string;
};
export function proverBack(w: World, s: Sys, size: Size): ProverBackView {
  const rp = s.replies_per_proof;
  const texts = [rp == null ? null : String(rp), formatted(s.once.seconds, fmt.gpus)] as const;
  const words = checkWords(s);
  return {
    name: backName(s.name),
    standing: standing(w, s),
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
    /* replies per proof missing are "not stated": the words are the cause */
    figs: figRow(
      [
        {
          k: 'rpp',
          part: 'replies-per-proof',
          label: rp === 1 ? 'Reply per proof' : 'Replies per proof',
          text: texts[0],
          missing: 'not stated',
          cause: '',
        },
        { k: 'once', part: 'one-time', label: 'One-time work', text: texts[1], cause: causeOf(s.once.seconds, null) },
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
    pin: pinLine(w, s),
    repo: (s.repo ?? '').split('/').pop() ?? '',
    commit: s.commit.slice(0, 7),
  };
}
