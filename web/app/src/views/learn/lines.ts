/* What a step of Learn says under its drawing, as a view model: the call (its lines, each of one kind), the terms it
   names, what the step means, a note, its rule and the ways deeper. StepText.tsx and Call.tsx map it to markup. A figure
   is a string of lib/format.ts; null where it is not measured. */

import { val } from '../../card/model';
import type { Figure } from '../../data/ip';
import type { Place } from './draw';
import type { Rich } from './marks';

/* a figure, or null where the record has none ("not measured") */
export type Shown = string | null;

/* one criterion in the scale of five: its step, its grade and its ink, and whether the grade is our reading */
export type FiveRow = { id: string; name: string; to: string; grade: string; ink: string; reading: boolean };
/* one criterion on its track of four grades: the grade printed at its place, or before the track when it is none of
   the four (Not stated, Not decided) */
export type Track = { at: number; grade: string; ink: string; reading: boolean };
export const SCALE: readonly string[] = ['Not met', 'Partly met', 'Mostly met', 'Met'];
/* every grade a criterion can take, the highest first, then the ones off the scale */
export const GRADES: readonly string[] = [...SCALE].reverse().concat('Not stated', 'Failed', 'Not decided');
/* another model of the ladder and its serving cost */
export type Other = { id: string; name: string; serve: Shown };

export type Line =
  | { k: 'pre'; text: string }
  | { k: 'hero'; fig: string }
  | { k: 'nil' }
  | { k: 'word'; text: string }
  | { k: 'post'; text: string }
  | { k: 'say'; r: Rich }
  | { k: 'sub'; r: Rich }
  | { k: 'state'; ink: string; text: string }
  | { k: 'five'; rows: readonly FiveRow[] }
  | { k: 'track'; track: Track }
  | { k: 'sum'; total: string; serve: string }
  | { k: 'pair'; q8: string; q4: string }
  | { k: 'others'; models: readonly Other[] };

/* the rule of a step: when a check passes and fails, or what each grade of a criterion needs, with the prover's own
   marked and why it has it */
export type Rule =
  | { k: 'check'; label: string; passes: Rich; fails: Rich }
  | {
      k: 'grade';
      label: string;
      grades: readonly { name: string; r: Rich; on: boolean }[];
      reason: { name: string; r: Rich } | null;
    };

export type Deep = { label: string; to: string };

/* a paragraph, keyed by its text */
export type Para = { key: string; r: Rich };

/* a step's body as written: the terms by name, what it means as texts (an empty one is left out) */
export type Draft = {
  call: readonly Line[];
  places: readonly Place[];
  terms: readonly string[];
  mean: readonly Rich[];
  note: string | null;
  rule: Rule | null;
  deep: readonly Deep[];
};
/* a step's body as drawn: each term a link to its entry, each meaning a paragraph */
export type Body = Omit<Draft, 'terms' | 'mean'> & { terms: readonly Para[]; mean: readonly Para[] };

export const empty: Draft = { call: [], places: [], terms: [], mean: [], note: null, rule: null, deep: [] };

/* a figure as Learn prints it: its numeral, then its unit where it ends on one of the card's units ('40.85×',
   '981.0 GPU-s'); a figure without one ('512 + 512') is all numeral */
export type FigParts = { num: string; unit: { k: 'x' } | { k: 'unit'; t: string } | null };
export function figParts(t: string): FigParts {
  const m = /^(.*?)(×| (?:ms|s|MB|GPU-s|%))$/.exec(t);
  if (!m) return { num: t, unit: null };
  const u = m[2] ?? '';
  return { num: m[1] ?? '', unit: u === '×' ? { k: 'x' } : { k: 'unit', t: u.trim() } };
}

/* the lines of a call: a lead-in, a figure, what it is of; a line with no words is left out */
export const pre = (t: string | null | undefined): Line[] => (t ? [{ k: 'pre', text: t }] : []);
export const post = (t: string | null | undefined): Line[] => (t ? [{ k: 'post', text: t }] : []);
export const hero = (fig: string): Line[] => [{ k: 'hero', fig }];
export const nil: Line[] = [{ k: 'nil' }];

/* a figure of the board as format.ts prints it, or null where it is not measured */
export const shown = (o: Figure | number | null | undefined, f: (n: number) => string): string | null => {
  const v = val(o);
  return v == null ? null : f(v);
};

/* a figure as the call's hero between its lead-in and what it is of, or "not measured" with its own lead-in and the
   cause */
export const figure = (lead: string, f: string | null, after: string, leadNil: string, cause: string): Line[] =>
  f == null ? [...pre(leadNil), ...nil, ...post(cause)] : [...pre(lead), ...hero(f), ...post(after)];
