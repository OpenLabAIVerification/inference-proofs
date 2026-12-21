/* The hover title of a card: the figures of the side up at four significant figures, one a line, where the print
   rounds them to two (STANDARD.md §12). A figure missing has none: the card says so in its place. The same figures
   stand on the prover's page, or the model's (web/DEPTH.md, "A hover title is a shaft, not a home"). */
import { assertNever } from '../../lib/assert';
import { fmt } from '../../lib/format';
import { formatted } from './figure';
import type { Item, Side } from './types';

type Line = readonly [name: string, text: string | null];
const lines = (l: readonly Line[]): string | undefined =>
  l.flatMap(([name, text]) => (text == null ? [] : [`${name}: ${text}`])).join('\n') || undefined;

/* a small card: its lead figure */
export function smallTitle(it: Item): string | undefined {
  return it.kind === 'prover' ? lines([['Proving vs serving', formatted(it.data.proving_x, fmt.x)]]) : undefined;
}

export function title(it: Item, side: Side): string | undefined {
  switch (it.kind) {
    case 'prover': {
      const s = it.data;
      return side === 'front'
        ? lines([
            ['Proving vs serving', formatted(s.proving_x, fmt.x)],
            ['Proof size', formatted(s.proof_bytes, fmt.mb)],
            ['Verify time', formatted(s.verify_s, fmt.s)],
            ['Token match', formatted(s.fidelity.percent, fmt.pct)],
          ])
        : lines([
            ['Generating and proving vs serving', formatted(s.total_x, fmt.x)],
            ['One-time work', formatted(s.once.seconds, fmt.gpus)],
          ]);
    }
    case 'model': {
      const r = it.data;
      return side === 'front'
        ? lines([
            ['Serving one reply', formatted(r.serving.seconds, fmt.gpus)],
            ...r.systems.map((s): Line => [`${s.name}, proving vs serving`, formatted(s.proving_x, fmt.x)]),
          ])
        : lines([['Serving throughput, tokens per GPU-second', formatted(r.serving.tokens_per_s, fmt.rate)]]);
    }
    case 'notrun':
    case 'pile':
      return undefined;
    default:
      return assertNever(it);
  }
}
