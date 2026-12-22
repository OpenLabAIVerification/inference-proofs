/* A prover's page and its deep dive as the frame knows them: what each reads of its address, the address written one
   way, the title, the place lit and the way back, the entries in the finder, and every address written (for the
   prerender).

   Addresses: /p/<id>[/<section>], ?back=1 when the held card shows its back; a section is one of SECTIONS, and Criteria
   takes a criterion's slug after it. /p/<id>/deep-dive[/<part>]: one of partsOf. */
import { deepDive, href, prover, slug } from '../../app/addr';
import type { Board, BoardSystem } from '../../app/board';
import { type FinderEntry, type Meta, NOTHING_HERE } from '../../app/views';

export const SECTIONS = [
  ['cost', 'Cost'],
  ['criteria', 'Criteria'],
  ['runs', 'Runs'],
] as const;
export type Section = (typeof SECTIONS)[number][0];
export const isSection = (s: string | null | undefined): s is Section => SECTIONS.some((x) => x[0] === s);

export type ProverParams = { id: string; section: Section | null; item: string | null; back: boolean };

/* what opens in a section: a criterion, by its slug */
export const itemOk = (s: Pick<BoardSystem, 'criteria'>, section: Section, item: string): boolean =>
  section === 'criteria' && s.criteria.some((c) => slug(c.name) === item);

export function params(
  b: Board,
  p: { id?: string | undefined; section?: string | undefined; item?: string | undefined },
  q: { back?: string | undefined },
): ProverParams {
  const id = p.id ?? '';
  const s = b.system(id);
  const section = s && isSection(p.section) ? p.section : null;
  const item = s && section && p.item && itemOk(s, section, p.item) ? p.item : null;
  return { id, section, item, back: !!s && q.back === '1' };
}
/* the address as the page reads it: an unknown section or item is dropped, and so is any other key of the query. An
   unknown prover keeps the address as typed. */
export const canon = (b: Board, p: ProverParams): string | null =>
  b.system(p.id) ? href(['p', p.id, p.section, p.item], p.back ? { back: 1 } : undefined) : null;

/* the h1 and the title of the page of an id the board does not hold */
export const NO_PROVER = 'Prover not found';

/* the title of a page: the prover and its section; an unknown prover; /p alone is no prover's page, the frame's page
   of nothing */
function titleOf(s: BoardSystem | null, p: ProverParams): string {
  const sec = SECTIONS.find((x) => x[0] === p.section);
  if (s) return s.name + (sec ? `: ${sec[1]}` : '');
  return p.id ? NO_PROVER : NOTHING_HERE;
}

export function meta(b: Board, p: ProverParams): Meta {
  const s = b.system(p.id);
  return {
    title: titleOf(s, p),
    description: '',
    place: s || p.id ? 'provers' : null,
    up: '/',
  };
}

/* ---------------- the deep dive ---------------- */
/* its parts in order: how the cost was measured, the words behind each grade, then what the verifier is given, the
   stated security, our checks and every session */
export type Part = { id: string; name: string };
export const partsOf = (s: Pick<BoardSystem, 'criteria'>): Part[] => [
  { id: 'cost', name: 'How the cost was measured' },
  ...s.criteria.map((c) => ({ id: slug(c.name), name: c.name })),
  { id: 'statement', name: 'What the verifier checks' },
  { id: 'security', name: 'Stated security' },
  { id: 'checks', name: 'Our checks' },
  { id: 'sessions', name: 'All sessions' },
];
export type DeepParams = { id: string; part: string | null };
export function deepParams(b: Board, p: { id: string; part?: string | undefined }): DeepParams {
  const s = b.system(p.id);
  return { id: p.id, part: (s && partsOf(s).find((x) => x.id === p.part)?.id) ?? null };
}
export const deepCanon = (b: Board, p: DeepParams): string | null => (b.system(p.id) ? deepDive(p.id, p.part) : null);
export function deepMeta(b: Board, p: DeepParams): Meta {
  const s = b.system(p.id);
  return {
    title: s ? `${s.name}: Deep dive` : NO_PROVER,
    description: '',
    place: 'provers',
    up: s ? prover(s.id) : '/',
  };
}

/* a row's name says the prover and the section; the prover's card, with its model, stands in the group above. The
   keys are one string, the words joined by a comma. */
export function finder(b: Board): FinderEntry[] {
  const row = (s: BoardSystem, name: string, to: string): FinderEntry => ({
    label: `${s.name}: ${name}`,
    kind: 'prover page',
    keys: [s.name, name].join(','),
    href: to,
  });
  return b.systems.flatMap((s) => [
    ...SECTIONS.map(([id, name]) => row(s, name, prover(s.id, id))),
    row(s, 'Deep dive', deepDive(s.id)),
  ]);
}

/* every path of a prover's page and of its deep dive, for the prerender (?back=1 is a query: the client draws it
   afresh) */
export function addresses(b: Board): string[] {
  return b.systems.flatMap((s) => [
    prover(s.id),
    ...SECTIONS.map(([sec]) => prover(s.id, sec)),
    ...s.criteria.map((c) => href(['p', s.id, 'criteria', slug(c.name)])),
    deepDive(s.id),
    ...partsOf(s).map((x) => deepDive(s.id, x.id)),
  ]);
}
