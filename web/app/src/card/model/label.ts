/* The label a reader of the page hears for a card: what the side up says, in one sentence. */

import type { Figure } from '../../data/ip';
import { assertNever } from '../../lib/assert';
import { params, times } from '../../lib/format';
import { publisher } from './prover';
import { causeOf, NIL, noBase, ranOn, rungOf, shortModel, val } from './read';
import { type Rank, standing } from './standing';
import type { Item, Side, Sys, World } from './types';

/* an incomplete row's sentence names every figure it lacks (STANDARD.md §4.1), the card face only the first */
function rankWords(rank: Rank | null, missing: readonly string[]): string {
  if (!rank) return '';
  switch (rank.at) {
    case 'placed':
      return `, ${rank.word} of ${rank.of} ranked on this model`;
    case 'incomplete':
      return `, not ranked: ${missing.join(', ')} missing`;
    default:
      return assertNever(rank);
  }
}

function prover(w: World, d: Sys, side: Side): string {
  const st = standing(w, d);
  const r = rungOf(w, d);
  const miss = (f: Figure | null): string => {
    const why = causeOf(f, noBase(r));
    return `${NIL}${why ? `, ${why}` : ''}`;
  };
  if (side === 'back') {
    const tx = val(d.total_x);
    const cost =
      tx == null
        ? `Generating and proving one reply vs. serving: ${miss(d.total_x)}`
        : `Generating and proving one reply costs ${times(tx)} plain serving`;
    return `${d.name} on ${ranOn(w, d)} (back). ${cost}. Checks: ${st.detail}.`;
  }
  const px = val(d.proving_x);
  const cost =
    px == null
      ? `Proving one reply vs. serving: ${miss(d.proving_x)}`
      : `Proving one reply costs ${times(px)} plain serving`;
  const pub = publisher(w, d);
  const by = pub?.kind === 'person' ? `${pub.handle} on GitHub` : pub?.name;
  return `${d.name} on ${ranOn(w, d)}. ${st.word}, ${st.detail}${rankWords(
    st.rank,
    d.incomplete.map((m) => m.name),
  )}. ${cost}.${by ? ` Published by ${by}.` : ''}`;
}

/* what a card is called, at every size: the name it prints */
export function cardName(it: Item): string {
  switch (it.kind) {
    case 'prover':
    case 'notrun':
      return it.data.name;
    case 'model':
      return shortModel(it.data.model);
    case 'pile':
      return `${it.data.count} ${it.data.label}`;
    default:
      return assertNever(it);
  }
}

/* a full card, on the side that is up */
export function label(w: World, it: Item, side: Side): string {
  switch (it.kind) {
    case 'prover':
      return prover(w, it.data, side);
    case 'model':
      return `${shortModel(it.data.model)}, ${params(it.data.parameters_total)} parameters`;
    case 'notrun':
      return side === 'back' ? `${it.data.name}, not run: ${it.data.reason}` : `${it.data.name}, not run`;
    case 'pile':
      return `${it.data.count} ${it.data.label}`;
    default:
      return assertNever(it);
  }
}
