/* A row of figures as a card prints it, three or two: a value and its name each, the figures at one size. Sizes in hundredths of the card's width. */
import { figSize, fill } from './fit';
import { NIL, splitUnit } from './read';
import type { PartName, Size } from './types';

/* a missing figure: its words, the size that holds them in their column (card.css: the small size, or this size where
   the small size would not) */
export type Value = { at: 'nil'; words: string; size: number } | { at: 'figure'; numeral: string; unit: string };
/* a value of a row: its key (what rolls when it changes), its part, its name */
export type Fig = { k: string; part: PartName; label: string; value: Value };

export type FigRow = { size: number; items: Fig[] };

/* a figure of a row as read from the record: its formatted text ('18.78 MB') or null, the words for it missing ("not
   measured" unless said) */
export type Entry = { k: string; part: PartName; label: string; text: string | null; missing?: string };

/* `room`: a column's, where its figure is set (24 in a row of three, 38 in a row of two) */
export function figRow(entries: readonly Entry[], room: number, size: Size): FigRow {
  const items = entries.map(({ k, part, label, text, missing = NIL }): Fig => {
    if (text == null) return { k, part, label, value: { at: 'nil', words: missing, size: fill(missing, room) } };
    const [numeral, unit] = splitUnit(text);
    return { k, part, label, value: { at: 'figure', numeral, unit } };
  });
  return {
    size: figSize(
      entries.map((e) => e.text),
      room,
      8.6,
      size,
    ),
    items,
  };
}
