/* The head of a prover's page: the standing as the title, the card's own figure (the total multiple, STANDARD.md §4.2
   #4) restated with what the card does not print (its n, its range, its parts in GPU-seconds), the proving multiple one size
   down with the replies a proof covers, the figures an incomplete row lacks, the stated security level beside the
   position (§9), then the facts. */
import type { BoardSystem } from '../../app/board';
import { val } from '../../card/model';
import type { Figure, Missing, Rung } from '../../data/ip';
import { params as paramsWords } from '../../lib/format';
import type { Ctx } from './ctx';
import { num, plural, short, sig, span } from './figures';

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

/* a position counts among the ranked provers (§9); a prover that passed and lacks a required figure is incomplete and
   has none (§4.1), nor has an earlier version, which leads to the current one */
export type Rank =
  | { kind: 'earlier'; newer: { id: string; name: string } }
  | { kind: 'place'; position: number; of: string }
  | { kind: 'none'; words: string }
  | null;
export function rankOf(s: BoardSystem): Rank {
  if (s.newer) return { kind: 'earlier', newer: s.newer };
  const placed = s.rungRef.systems.filter((x) => x.position != null).length;
  if (s.position != null) return placed < 2 ? null : { kind: 'place', position: s.position, of: `of ${placed} ranked` };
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

/* a multiple of the head: its figure (null when the board holds none, with the record that says why) and its words */
export type Claim = { o: Figure | null; n: string | null; span: string };
const claimOf = (o: Figure | null): Claim => {
  const v = val(o);
  return { o, n: v == null ? null : sig(v), span: span(o, 'x') };
};

export type HeadView = {
  standing: string;
  rank: Rank;
  /* the figures the row lacks, each with why (§4.1) */
  missing: string[];
  /* the publisher's words on soundness at the pin, or none read (§4.2 #19) */
  security: string | null;
  /* proving one reply against serving it, the card's own figure and the headline, the one the order ranks by (§9) */
  lead: Claim;
  /* generating and proving one reply against serving it */
  total: Claim;
  /* why serving has no figure, under each multiple */
  cause: string | null;
  per: string;
  /* the parts of a further reply, in held GPU-seconds */
  sum: string | null;
  rate: string | null;
};
export function headView(c: Ctx): HeadView {
  const { s, gpu } = c;
  const r = s.rungRef;
  const served = val(r.serving.seconds);
  const gen = val(s.generation_s);
  const prov = val(s.proving_s);
  const tps = val(s.tokens_per_s);
  const parts =
    gen != null && prov != null && served != null
      ? `${num(gen, 'gpus')} GPU-s generation + ${num(prov, 'gpus')} GPU-s proving, vs. ${num(served, 'gpus')} GPU-s serving`
      : null;
  return {
    standing: standingWords(s),
    rank: rankOf(s),
    missing: s.incomplete.map(missingWords),
    security: s.security?.words ?? null,
    lead: claimOf(s.proving_x),
    total: claimOf(s.total_x),
    cause: served == null ? r.serving.cause : null,
    per: `${plural(s.replies_per_proof ?? 0, 'reply', 'replies')} per proof`,
    sum: val(s.total_x) == null ? null : parts,
    rate: tps == null ? null : `${sig(tps)} proved tokens/s per ${gpu}`,
  };
}

/* the facts under the head, each with the part of the card it is */
export type Pin = NonNullable<NonNullable<Ctx['sys']>['pin']>;
export type Fact =
  | { k: 'Model'; part: 'model'; rung: string; name: NamePart[]; words: string }
  | { k: 'Source'; part: 'imprint'; source: { href: string; text: string; at: string } | null }
  | { k: 'Paper'; href: string }
  | { k: 'Scope'; words: string }
  | { k: 'Earlier version'; versions: { id: string; name: string }[] }
  | { k: 'Version'; part: 'pin'; pin: Pin; upstream: string };
export function factsOf(c: Ctx): Fact[] {
  const { s, ip, sys } = c;
  const r = s.rungRef;
  const n = s.sessions.length;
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
  facts.push({
    k: 'Scope',
    words: `${n ? `${plural(n, 'session')} · ` : ''}${ip.request.prompt_tokens} prompt tokens, ${ip.request.output_tokens} reply tokens, ${ip.request.decoding}`,
  });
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
