/* The card's vocabulary: what a card prints, at which size, on which side, and the names of the parts of its print. */
import type { IP, NotRun, Rung, System } from '../../data/ip';
import type { Note } from '../../data/note';
import type { View } from '../../data/view';

export type Side = 'front' | 'back';
/* a full card prints its parts on a sheet of 50 by 76; a small one is the sheet cut down to a strip, one face only */
export type FullSize = 'hand' | 'table';
export type SmallSize = 'mini' | 'plate';
export type Size = FullSize | SmallSize;
export const isSmall = (size: Size): size is SmallSize => size === 'mini' || size === 'plate';

/* a system as a view holds it: with its model (app/board.ts) or as stored */
export type Sys = System & { rungRef?: Rung };
/* a pile: '19 systems not run', '32 more provers' */
export type Pile = { count: number; label: string };
export type Item =
  | { kind: 'prover'; data: Sys }
  | { kind: 'model'; data: Rung }
  | { kind: 'notrun'; data: NotRun }
  | { kind: 'pile'; data: Pile };
export type Kind = Item['kind'];
/* the kinds printed on both sides; a pile has a front only */
export type Sided = Exclude<Item, { kind: 'pile' }>;

/* The parts of a full card's print, as the card names them in data-part. A criterion and a check are named by their
   id: `criterion:<id>`, `check:<id>`. */
export type PartName =
  | 'name'
  | 'standing'
  | 'model'
  | 'position'
  | 'proving'
  | 'replies-per-proof'
  | 'proof-size'
  | 'verify-time'
  | 'fidelity'
  | 'criteria'
  | `criterion:${string}`
  | 'imprint'
  | 'version'
  | 'total'
  | 'one-time'
  | 'checks'
  | `check:${string}`
  | 'pin';
export type Parts = { front: PartName[]; back: PartName[] };

/* the parts printed (the `show` prop): every part, or the parts kept and the parts around them */
export type Keep = ReadonlySet<string> | null;
/* the part under the card's foil, on the side that is up; a part on the side turned away is not marked */
export type Mark = { at: 'none' } | { at: 'part'; part: PartName; side: Side };
export const NO_MARK: Mark = { at: 'none' };

export type World = {
  ip: IP;
  /* the site's view of the board: the reading flag of a grade, the line on a changed pin, the cited fact of a system
     not run. Without it those are not printed. */
  view: View | null;
  note: Note;
  /* the site's text with its retired words changed (app/words.ts) */
  words: (text: string) => string;
  /* the width of the figure block of every small prover card, in px: what the widest figure of the board needs */
  miniWide: number;
};
