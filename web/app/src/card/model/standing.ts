/* A prover's standing in words: what is missing counted from the record's checks, in the fullest form each width of
   card holds, and its place among the provers that passed on its model. */
import type { Check } from '../../data/ip';
import { nth } from '../../lib/format';
import { line, SMALL, SMALL_PX, TABLE_MIN } from './fit';
import { checkName, isOpen, rungOf } from './read';
import type { Sys, World } from './types';

/* A place among the ranked provers on this model: "2nd of 3" printed, "2nd of 3 ranked" heard. With one ranked there is
   no place to print. A prover that passed and lacks a required figure is incomplete and has no place (STANDARD.md §4.1,
   §9): it names the first figure it lacks. */
export type Rank =
  | { at: 'placed'; n: number; of: number; word: string; long: string; short: string }
  | { at: 'incomplete'; figure: string; reason: string };
export type Standing = {
  word: string;
  passed: boolean;
  /* the full sentence */
  detail: string;
  /* every form, the fullest first */
  forms: readonly string[];
  /* the fullest forms that fit in the chip at the end of the publisher's line: on a card in hand, on a card on the
     table (280 px and up) and on the narrowest card on the table (256 px) */
  long: string;
  mid: string;
  short: string;
  failed: number;
  held: Check[];
  und: Check[];
  failedList: Check[];
  /* the one cause every open check gives, when they all give the same */
  cause: string | null;
  /* "not run yet" when the open checks are ours to run, else "not decided" */
  open: string;
  ours: boolean;
  rank: Rank | null;
};

const openOf = (c: Check): string => (c.cause === 'not run' ? 'not run yet' : 'not decided');

/* the forms of the standing, the fullest first */
function forms(s: Sys, held: Check[], failed: Check[], und: Check[], ours: boolean): string[] {
  const n = s.checks.length;
  const passedForm = `${held.length} of ${n} checks passed`;
  if (s.passed) return [passedForm];
  const openWord = ours ? 'not run yet' : 'not decided';
  /* one or two checks are named; more are counted */
  const named =
    failed.length + und.length <= 2
      ? [...failed.map((c) => `${checkName(c)} failed`), ...und.map((c) => `${checkName(c)} ${openOf(c)}`)].join(', ')
      : null;
  const f0 = failed[0];
  const u0 = und[0];
  let one: string | null = null;
  if (failed.length + und.length === 1) one = f0 ? `${f0.name} check failed` : `${u0?.name} check ${openWord}`;
  let all: (string | null)[];
  if (failed.length && und.length)
    all = [
      named,
      `${failed.length} of ${n} checks failed, ${und.length} ${openWord}`,
      `${failed.length} failed, ${und.length} ${openWord}`,
      /* where both do not fit, the failure is the one said */
      `${failed.length} of ${n} checks failed`,
      `${failed.length} of ${n} failed`,
      `${failed.length} failed`,
    ];
  else if (failed.length)
    all = [
      one,
      named,
      `${failed.length} of ${n} checks failed`,
      `${failed.length} of ${n} failed`,
      `${failed.length} failed`,
    ];
  else if (ours)
    all = [
      one,
      named,
      `${und.length} of ${n} checks not run yet`,
      `${und.length} of ${n} not run yet`,
      `${und.length} not run yet`,
    ];
  else
    all = [
      one,
      named,
      `${und.length} of ${n} checks not decided`,
      `${und.length} of ${n} not decided`,
      `${und.length} not decided`,
    ];
  return all.filter((f): f is string => !!f);
}

function rankOf(w: World, s: Sys): Rank | null {
  if (!s.passed) return null;
  const miss = s.incomplete[0];
  if (s.position == null) return miss ? { at: 'incomplete', figure: miss.name, reason: miss.reason } : null;
  const r = rungOf(w, s);
  const ranked = r ? r.systems.filter((x) => x.position != null).length : 0;
  if (ranked <= 1) return null;
  const tail = `of ${ranked}`;
  return { at: 'placed', n: s.position, of: ranked, word: nth(s.position), long: tail, short: tail };
}

/* the room at the end of the publisher's line, in hundredths of the card: half the print */
export const END = 44;
/* a chip's width in em of its type (card.css .ipc-chip) */
const chip = (t: string): number => line(t, 800, 0.05) + 0.8;

/* The standing in words, with what is missing counted from the record's checks. A check not decided says whose move it
   is when the record does: "not run" is ours, and is said "not run yet", with "our" where the line has room for the
   noun ("4 of our 6 checks not run yet"). */
export function standing(w: World, s: Sys): Standing {
  const held = s.checks.filter((c) => c.state === 'held');
  const failed = s.checks.filter((c) => c.state === 'failed');
  const und = s.checks.filter(isOpen);
  const causes = [...new Set(und.map((c) => c.cause).filter((c): c is string => !!c))];
  const cause = und.length > 0 && causes.length === 1 && und.every((c) => c.cause) ? (causes[0] ?? null) : null;
  const ours = cause === 'not run';
  const all = forms(s, held, failed, und, ours);
  /* widths: in hundredths of the card for a card in hand; in px at the floors of the narrowest card on the table */
  const last = all[all.length - 1] ?? '';
  const fitted = (room: number, size: number): string => all.find((f) => chip(f) * size <= room) ?? last;
  return {
    word: s.standing,
    passed: s.passed,
    detail: all[0] ?? '',
    forms: all,
    long: fitted(END, SMALL.hand),
    mid: fitted((280 * END) / 100, SMALL_PX),
    short: fitted((TABLE_MIN * END) / 100, SMALL_PX),
    failed: failed.length,
    held,
    und,
    failedList: failed,
    cause,
    open: ours ? 'not run yet' : 'not decided',
    ours,
    rank: rankOf(w, s),
  };
}

/* a check is passed, failed or not decided; "not run" is our move: the row says "Not run yet" */
const checkForms = (c: Check): string[] => {
  if (c.cause === 'not run') return ['Not run yet'];
  return c.cause ? [`Not decided: ${c.cause}`, c.cause] : ['Not decided'];
};
/* The words of each check's row: [on a card in hand, on the table]. The rows of one card that are not decided share one
   form: the fullest that fits beside the longest of their names. */
export function checkWords(s: Sys): (c: Check) => [string, string] {
  const und = s.checks.filter(isOpen);
  const longest = Math.max(0, ...und.map((c) => line(checkName(c), 800, 0.03)));
  const room = (88.8 - 2.7 - 2.2 - 2.2) / SMALL.hand;
  const nForms = Math.max(1, ...und.map((c) => checkForms(c).length));
  const pick = (f: string[], at: number): string => f[Math.min(at, f.length - 1)] ?? '';
  let at = 0;
  while (at < nForms - 1 && und.some((c) => longest + line(pick(checkForms(c), at), 800, 0.035) + 0.4 > room)) at++;
  return (c) => {
    switch (c.state) {
      case 'held':
        return ['Passed', 'Passed'];
      case 'failed':
        return ['Failed', 'Failed'];
      default:
        return [pick(checkForms(c), at), c.cause === 'not run' ? 'Not run yet' : c.cause || 'Not decided'];
    }
  };
}
