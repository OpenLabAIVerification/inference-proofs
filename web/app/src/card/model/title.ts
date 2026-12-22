/* The hover title of a card: the figures its side up rounds, as a page prints them, one a line (STANDARD.md §12). A
   figure the card prints as a page does has no line, nor has a missing one: the card says so in its place. The same
   figures stand on the prover's page, or the model's (web/DEPTH.md, "A hover title is a shaft, not a home"). */
import type { Figure } from '../../data/ip';
import { assertNever } from '../../lib/assert';
import { cardFmt, fmt } from '../../lib/format';
import { formatted } from './figure';
import type { Item, Side } from './types';

type Line = readonly [name: string, figure: Figure | null, unit: keyof typeof fmt];
const lines = (l: readonly Line[]): string | undefined =>
  l
    .flatMap(([name, figure, unit]) => {
      const full = formatted(figure, fmt[unit]);
      return full == null || full === formatted(figure, cardFmt[unit]) ? [] : [`${name}: ${full}`];
    })
    .join('\n') || undefined;

/* a small card: its lead figure */
export function smallTitle(it: Item): string | undefined {
  return it.kind === 'prover' ? lines([['Proving vs serving', it.data.proving_x, 'x']]) : undefined;
}

export function title(it: Item, side: Side): string | undefined {
  switch (it.kind) {
    case 'prover': {
      const s = it.data;
      return side === 'front'
        ? lines([
            ['Proving vs serving', s.proving_x, 'x'],
            ['Proof size', s.proof_bytes, 'mb'],
            ['Verify time', s.verify_s, 's'],
          ])
        : lines([
            ['Generating and proving vs serving', s.total_x, 'x'],
            ['One-time work', s.once.seconds, 'gpus'],
          ]);
    }
    case 'model': {
      const r = it.data;
      return side === 'front'
        ? lines([
            ['Serving one reply', r.serving.seconds, 'gpus'],
            ...r.systems.map((s): Line => [`${s.name}, proving vs serving`, s.proving_x, 'x']),
          ])
        : lines([['Serving throughput, tokens per GPU-second', r.serving.tokens_per_s, 'rate']]);
    }
    case 'notrun':
    case 'pile':
      return undefined;
    default:
      return assertNever(it);
  }
}
