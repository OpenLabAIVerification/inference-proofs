/* The same sheet cut down, for a list and the chart: what a small card (mini, plate) prints. Sizes in px. */
import { assertNever } from '../../lib/assert';
import { cardFmt, params } from '../../lib/format';
import { formatted } from './figure';
import { miniNeed, type SmallName, smallName } from './fit';
import { cardName } from './label';
import { val } from './read';
import { standing } from './standing';
import type { Item, SmallSize, World } from './types';

/* what stands beside the name: a prover's figure block and standing, a model's parameters, or the dark stock of a
   system not run and of a pile */
export type SmallBody =
  | { at: 'prover'; passed: boolean; word: string; figure: string | null; wide: number }
  | { at: 'model'; params: string }
  | { at: 'dark' };
export type SmallView = { label: string; text: string; name: SmallName; body: SmallBody };

function body(w: World, it: Item): { label: string; text: string; body: SmallBody } {
  switch (it.kind) {
    case 'prover': {
      const d = it.data;
      const st = standing(d);
      /* the headline: proving one reply against serving it (STANDARD.md §4.2 #5) */
      const px = val(d.proving_x);
      const figure = formatted(px, cardFmt.num);
      const wide = figure == null ? w.miniWide : Math.max(w.miniWide, miniNeed(figure));
      const cost = px == null ? '' : `, proving costs ${cardFmt.x(px)} plain serving`;
      return {
        label: `${d.name}, ${st.word}${cost}`,
        text: cardName(it),
        body: { at: 'prover', passed: st.passed, word: st.word, figure, wide },
      };
    }
    case 'model': {
      const name = cardName(it);
      return {
        label: name,
        text: name,
        body: { at: 'model', params: `${params(it.data.parameters_total)} parameters` },
      };
    }
    case 'notrun':
      return { label: `${it.data.name}, not run`, text: cardName(it), body: { at: 'dark' } };
    case 'pile': {
      const name = cardName(it);
      return { label: name, text: name, body: { at: 'dark' } };
    }
    default:
      return assertNever(it);
  }
}

/* the room for the name: a plate's width; a mini's, less its figure block */
function room(size: SmallSize, b: SmallBody): number {
  if (size === 'plate') return 106;
  switch (b.at) {
    case 'prover':
      return 172 - b.wide - 16;
    case 'dark':
      return 116;
    case 'model':
      return 150;
    default:
      return assertNever(b);
  }
}

export function small(w: World, it: Item, size: SmallSize): SmallView {
  const b = body(w, it);
  /* the name goes on two lines where the card has the height for it: a plate, a mini with nothing under its name */
  const canTwo = size === 'plate' || b.body.at === 'dark';
  return { ...b, name: smallName(b.text, room(size, b.body), size === 'plate' ? 17 : 19, canTwo) };
}
