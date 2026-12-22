/* Type set to fit: the sizes and the line breaks a card prints, from the widths of lib/measure.ts (the same on the
   server and in the browser). A size is in hundredths of the card's width unless it says px. */
import type { IP } from '../../data/ip';
import { cardFmt } from '../../lib/format';
import { em } from '../../lib/measure';
import { splitUnit, val } from './read';
import type { Size } from './types';

/* a line of small display type, tracked: its width in em of its own size */
export const line = (t: string, weight: number, track: number): number =>
  em(t.toUpperCase(), weight) + t.length * track;

/* a line of small type (card.css .ipc-lab) set on `room`: the size at which it fills it, taken down to a hundredth */
export const fill = (t: string, room: number): number => Math.floor((room / line(t, 800, 0.035)) * 100) / 100;
/* the print's width, less a margin for another engine's widths */
export const SHEET = 87;

/* a name on one line at `max` if it fits the room, a little smaller if it nearly does, else on two lines at `two` */
export type NameFit = { ns: number; long: boolean };
export function nameSize(name: string, max: number, room: number, two: number): NameFit {
  const w = em(name.toUpperCase());
  if (w * max <= room) return { ns: max, long: false };
  if (room / w >= max * 0.6) return { ns: +(room / w).toFixed(2), long: false };
  return { ns: two, long: true };
}

/* the narrowest a card on the table is drawn, in px: five to a row on a 1440 px window */
export const TABLE_MIN = 256;
/* the small size of a card (card.css --fd), at the narrowest the size is drawn: hundredths of the width */
export const SMALL = { hand: 4.55, table: +((14.5 / TABLE_MIN) * 100).toFixed(2) } as const;
/* the small size in px where it stops scaling down (card.css --fd) */
export const SMALL_PX = 14.5;

/* the figures of one row share one size: the largest at which the widest of them fits its column */
export function figSize(texts: readonly (string | null)[], room: number, max: number, size: Size): number {
  const fd = size === 'hand' ? SMALL.hand : SMALL.table;
  let fs = max;
  for (const t of texts) {
    if (!t) continue;
    const [n, u] = splitUnit(t);
    const unit = u ? (em(u, 800) + u.length * 0.02 + 0.24) * fd : 0;
    fs = Math.min(fs, (room - unit) / em(n, 800));
  }
  return +Math.max(4, fs).toFixed(2);
}

/* large words on one line if they fit at `max`, else on two balanced lines, broken where the wider line is narrowest */
export type Wrapped = readonly [string] | readonly [string, string];
export type Two = { size: number; lines: Wrapped };
export function fitTwo(text: string, max: number, room: number, min = 0): Two {
  const words = text.toUpperCase().split(' ');
  const one = em(words.join(' '));
  if (one * max <= room || words.length < 2) return { size: +Math.min(max, room / one).toFixed(2), lines: [text] };
  let best = Number.POSITIVE_INFINITY;
  let at = 1;
  for (let i = 1; i < words.length; i++) {
    const w = Math.max(em(words.slice(0, i).join(' ')), em(words.slice(i).join(' ')));
    if (w < best) {
      best = w;
      at = i;
    }
  }
  const raw = text.split(' ');
  return {
    size: +Math.max(min, Math.min(max, room / best)).toFixed(2),
    lines: [raw.slice(0, at).join(' '), raw.slice(at).join(' ')],
  };
}
/* the lead numeral of a field, with room for its unit (0.32 em for ×) */
export const leadSize = (t: string, max: number, unit = 0.32): number =>
  +Math.min(max, 88.2 / (em(t) + unit)).toFixed(2);
/* the words that stand where a numeral would */
export const nilSize = (t: string, max: number): number => +Math.min(max, 87 / em(t.toUpperCase())).toFixed(2);

/* ---------- the small cards, in px ---------- */
/* The lead figure is one size on every small card: the block is as wide as its figure needs. The field of every
   small prover card has one width, so that the names of a column share a left edge: what the widest figure of the
   board needs, 62 px at least ("24,000×"; the body of a 172 px card then holds NOT PASSED YET). */
const MINI_FIG = 15.5;
export const MINI_WIDE = 62;
export const miniNeed = (t: string): number => Math.ceil(em(t) * MINI_FIG + em('×') * 12 + 1 + 12);
export function miniWide(ip: IP): number {
  return Math.max(
    MINI_WIDE,
    ...ip.rungs
      .flatMap((r) => r.systems)
      .map((s) => {
        const x = val(s.proving_x);
        return x == null ? 0 : miniNeed(cardFmt.num(x));
      }),
  );
}
/* the name of a small card: on one line at 13 to `max` px, or on two where the card has the height for it (a plate,
   a small card with nothing under its name): it is never cut there */
export type SmallName = { two: true; size: number; lines: Wrapped } | { two: false; size: number };
export function smallName(name: string, room: number, max: number, canTwo: boolean): SmallName {
  const one = room / em(name.toUpperCase());
  if (one < 13 && canTwo) {
    const f = fitTwo(name, 15, room, 12);
    return { two: true, size: +f.size.toFixed(1), lines: f.lines };
  }
  return { two: false, size: +Math.max(13, Math.min(max, one)).toFixed(1) };
}
