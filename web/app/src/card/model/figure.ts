/* A figure as a card prints it in a field: the numeral in its sentence, or the words that stand where it would. */
import type { Figure } from '../../data/ip';
import { cardFmt } from '../../lib/format';
import { fill, leadSize, nilSize, SHEET } from './fit';
import { NIL, val } from './read';
export const formatted = (o: Figure | number | null, f: (x: number) => string): string | null => {
  const x = val(o);
  return x == null ? null : f(x);
};

/* The sentence of a field: its words, the numeral, its last words; `note` travels with the figure, against the right
   margin of the last line. With no figure there is no sentence to keep: the quantity is named (`noun`), the words
   stand where the numeral would, then the cause on one line (`fit`: the size that holds it). */
export type Sentence =
  | { at: 'nil'; noun: string; words: string; size: number; cause: string; fit: number }
  | { at: 'figure'; before: string; numeral: string; size: number; after: string; note: string };
export function sentence(o: {
  before: string;
  figure: Figure | null;
  after: string;
  max: number;
  cause: string | null;
  note: string;
  noun: string;
}): Sentence {
  const x = val(o.figure);
  if (x == null) {
    const cause = o.cause ?? '';
    const fit = cause ? fill(cause, SHEET) : 0;
    return { at: 'nil', noun: o.noun, words: NIL, size: nilSize(NIL, o.max * 0.54), cause, fit };
  }
  const numeral = cardFmt.num(x);
  return { at: 'figure', before: o.before, numeral, size: leadSize(numeral, o.max), after: o.after, note: o.note };
}
