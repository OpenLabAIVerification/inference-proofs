/* The head of a prover's page: what its headline multiple means in plain time, then the facts (its model, its source,
   its versions). A prover that has not passed, or lacks a required figure, says so first (STANDARD.md §4.1, §9); one that
   passed does not: every prover ranked has. */
import type { BoardSystem } from '../../app/board';
import { val } from '../../card/model';
import type { Missing, Rung } from '../../data/ip';
import { params as paramsWords } from '../../lib/format';
import { modelName } from './costing';
import type { Ctx } from './ctx';
import { short, sig } from './figures';
import { secondsWords } from './stand';

/* one shape for every prover: how many of our checks passed, then how many did not and why */
export function standingWords(s: Pick<BoardSystem, 'checks'>): string {
  const n = s.checks.length;
  const held = s.checks.filter((c) => c.state === 'held').length;
  const failed = s.checks.filter((c) => c.state === 'failed').length;
  const open = s.checks.filter((c) => c.state !== 'held' && c.state !== 'failed');
  const why = open.every((c) => c.cause === 'not run') ? 'not run yet' : 'not decided';
  const rest = [failed ? `${failed} failed` : '', open.length ? `${open.length} ${why}` : ''].filter(Boolean);
  return `${held} of ${n} checks passed${rest.length ? `, ${rest.join(', ')}` : ''}`;
}
export function modelWords(r: Pick<Rung, 'publisher' | 'parameters_total' | 'parameters_active'>): string {
  const t = r.parameters_total;
  const a = r.parameters_active;
  const kind =
    a && a !== t ? `Mixture of experts, ${paramsWords(t)} total, ${paramsWords(a)} active` : `Dense, ${paramsWords(t)}`;
  return `${r.publisher} · ${kind}`;
}

/* what stands over the sentence: an earlier version leads to the current one, and a prover that passed and lacks a
   required figure says that it is not ranked (§4.1). A position is not printed: the order of the cards shows it (§9) */
export type Rank = { kind: 'earlier'; newer: { id: string; name: string } } | { kind: 'none'; words: string } | null;
export function rankOf(s: BoardSystem): Rank {
  if (s.newer) return { kind: 'earlier', newer: s.newer };
  if (s.passed && s.incomplete.length) return { kind: 'none', words: 'Incomplete, not ranked' };
  return null;
}
/* each required figure the row lacks, by its number in §4.2, and why */
export const missingWords = (m: Missing): string => `#${m.figure} ${m.name}: ${m.reason}`;

/* a name with a hyphen stays whole on its line: the name in parts, each one whole or not, keyed by where it starts */
export type NamePart = { at: number; text: string; whole: boolean };
export function nameParts(name: string): NamePart[] {
  const out: NamePart[] = [];
  let at = 0;
  name.split(/(\S+-\S+)/).forEach((text, i) => {
    if (text) out.push({ at, text, whole: i % 2 === 1 });
    at += text.length;
  });
  return out;
}

export type HeadView = {
  standing: string;
  rank: Rank;
  /* the figures the row lacks, each with why (§4.1) */
  missing: string[];
  /* what the headline multiple means: one second of serving, and the time proving it takes; null when not measured */
  say: { model: string; takes: string } | null;
};
export function headView(c: Ctx): HeadView {
  const { s } = c;
  const x = val(s.proving_x);
  return {
    standing: standingWords(s),
    rank: rankOf(s),
    missing: s.incomplete.map(missingWords),
    say: x == null ? null : { model: modelName(c), takes: secondsWords(x) },
  };
}

/* the facts under the head, each with the part of the card it is */
export type Pin = NonNullable<NonNullable<Ctx['sys']>['pin']>;
export type Fact =
  | { k: 'Model'; part: 'model'; rung: string; name: NamePart[]; words: string }
  | { k: 'Source'; part: 'imprint'; source: { href: string; text: string; at: string } | null }
  | { k: 'Paper'; href: string }
  | { k: 'Earlier version'; versions: { id: string; name: string }[] }
  | { k: 'Version'; part: 'pin'; pin: Pin; upstream: string };
export function factsOf(c: Ctx): Fact[] {
  const { s, sys } = c;
  const r = s.rungRef;
  const pin = sys?.pin ?? null;
  const facts: Fact[] = [
    { k: 'Model', part: 'model', rung: r.id, name: nameParts(r.model), words: modelWords(r) },
    {
      k: 'Source',
      part: 'imprint',
      source: s.repo
        ? {
            href: pin ? String(pin.url) : `https://github.com/${s.repo}/tree/${s.commit}`,
            text: s.repo + (pin ? ` #${pin.pull}` : ''),
            at: `at commit ${short(s.commit)}`,
          }
        : null,
    },
  ];
  if (sys?.paper) facts.push({ k: 'Paper', href: sys.paper });
  if (s.older.length) facts.push({ k: 'Earlier version', versions: s.older });
  if (pin)
    facts.push({
      k: 'Version',
      part: 'pin',
      pin,
      upstream: `upstream ${short(pin.upstream_commit)}: ${pin.upstream_outcome} (`,
    });
  return facts;
}

/* the name strip that rides over the rail under 1180 px: the prover, its model in its first three words, its figure */
export function stripOf(c: Ctx): { model: string; x: string | null } {
  const px = val(c.s.proving_x);
  return { model: c.s.rungRef.model.split(' ').slice(0, 3).join(' '), x: px == null ? null : sig(px) };
}
