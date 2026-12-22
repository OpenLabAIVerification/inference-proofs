/* What a prover's page holds beside its record, as one value: the address it stands for, the criterion open, the
   side of the card, and what it does once it has drawn (its landing). Every change is a pure step: an
   address handed over by the router (arrive), a link to the address shown (again), or a gesture of the reader's (turn,
   a criterion, a section read). A gesture's step stands for a new address, which the page then writes itself
   (replace); when the router hands that address back, the page already stands for it and nothing happens.

   History: everything on this page replaces the address (a turn, a section scrolled to, a criterion opened or
   closed, the next prover with the arrows); a link to another screen pushes. Back, Forward and a reload put the
   page back as it was: the card on its side, the criterion open, nothing plays. */
import { canonical, href } from '../../app/addr';
import { assertNever } from '../../lib/assert';
import type { ProverParams, Section } from './def';

/* the criterion open (its slug), and whether its opening plays */
export type Crit = { slug: string; play: boolean } | null;
/* a place of the page: a section, and in it a criterion */
export type Target = { section: Section | null; item: string | null };

/* what the page does once it has drawn */
export type Landing =
  /* nothing */
  | { kind: 'stay' }
  /* the address of the state written (a gesture of the reader's) */
  | { kind: 'write' }
  /* the page drawn: once the faces are in, it lands on the address's section, unless the frame puts the reader back */
  | { kind: 'first'; to: Target }
  /* another prover: its section, else the top of the page, unless the frame puts the reader back */
  | { kind: 'prover'; to: Target }
  /* another address of this prover, or a link to the one shown: the page travels to what it names (to), and writes
     the address again when the card keeps the side it shows (write) */
  | { kind: 'move'; to: Target | null; smooth: boolean; write: boolean };

export type PageState = {
  /* the address the page stands for (the router's, or the one a gesture asks the page to write) */
  params: ProverParams;
  /* the last address the router handed over: a new one is met once */
  taken: string;
  /* the addresses the page has written and the router has not handed back yet, oldest first */
  wrote: readonly string[];
  crit: Crit;
  back: boolean;
  /* the frame's count of links to the address shown, as the page last met it */
  same: number;
  landing: Landing;
};

/* the address of the page's state, written one way */
export const addrOf = (x: ProverParams): string =>
  canonical(href(['p', x.id, x.section, x.item], x.back ? { back: 1 } : undefined));

const critOf = (p: ProverParams): Crit => (p.section === 'criteria' && p.item ? { slug: p.item, play: false } : null);
const to = (p: ProverParams): Target => ({ section: p.section, item: p.item });

export function initial(p: ProverParams, same: number): PageState {
  return {
    params: p,
    taken: addrOf(p),
    wrote: [],
    crit: critOf(p),
    back: p.back,
    same,
    landing: { kind: 'first', to: to(p) },
  };
}

/* how the frame reached the address: Back or Forward (pop), and whether the screen is put back as it was (still) */
export type How = { pop: boolean; still: boolean };

/* the page writes an address: the router hands it back later, after any written before it */
export function written(st: PageState, a: string): PageState {
  return { ...st, wrote: [...st.wrote, a] };
}

/* an address handed over by the router: met once. One the page wrote itself (or the one it stands for) changes
   nothing more, and the ones it wrote before are past. */
export function arrive(st: PageState, p: ProverParams, how: How): PageState {
  const a = addrOf(p);
  if (a === st.taken) return st;
  const mine = st.wrote.indexOf(a);
  if (mine >= 0) return { ...st, taken: a, wrote: st.wrote.slice(mine + 1) };
  if (a === addrOf(st.params)) return { ...st, taken: a };
  /* another prover (the arrows, a link to its page): the sheet is drawn again from its address */
  if (p.id !== st.params.id) return { ...initial(p, st.same), landing: { kind: 'prover', to: to(p) } };
  /* Back and Forward put the card back on the side it showed, and an address that asks for the back gets it. A link
     inside the page does not turn a card that lies on its back: the address takes the side the card shows. */
  const back = how.pop || p.back ? p.back : st.back;
  const q: ProverParams = { ...p, back };
  let crit = st.crit;
  if (p.section === 'criteria') {
    const slug = p.item;
    crit = slug ? { slug, play: slug !== st.crit?.slug && !how.still } : null;
  }
  const moved = q.section !== st.params.section;
  return {
    ...st,
    params: q,
    taken: a,
    wrote: [],
    crit,
    back,
    landing: { kind: 'move', to: moved || q.item ? to(q) : null, smooth: !how.pop, write: back !== p.back },
  };
}

/* a link to the address already shown: its place is brought back in sight */
export function again(st: PageState, same: number): PageState {
  if (same === st.same) return st;
  return { ...st, same, landing: { kind: 'move', to: to(st.params), smooth: true, write: false } };
}

/* ---------------- the reader's gestures: each stands for the address the page then writes ---------------- */
const at = (st: PageState, section: Section | null, item: string | null): ProverParams => ({
  ...st.params,
  section,
  item,
  back: st.back,
});
/* each gesture's landing is a value of its own: the page writes once for each */
const write = (): Landing => ({ kind: 'write' });
/* the card turned: a turn is no step of the history */
export function turn(st: PageState): PageState {
  const back = !st.back;
  return { ...st, back, params: { ...st.params, back }, landing: write() };
}
/* a criterion opened or closed by the reader: its opening plays unless the screen is put back */
export function toggleCrit(st: PageState, slug: string, open: boolean, still: boolean): PageState {
  return {
    ...st,
    crit: open ? { slug, play: !still } : null,
    params: at(st, 'criteria', open ? slug : null),
    landing: write(),
  };
}
/* a section read (scrolled to, a tab followed): the address names it, and no item */
export function read(st: PageState, section: Section | null): PageState {
  return { ...st, params: at(st, section, null), landing: write() };
}

/* the address follows the section read once the reader has moved: not to a section it already names, and not to the
   page's top while it names an item */
export const follows = (params: ProverParams, now: Section | null): boolean =>
  (params.section ?? null) !== now && !(now == null && params.item);

/* ---------------- the rail: where the reader is ---------------- */
export type Rail =
  /* not landed yet: the rail says the address's section (the frame the server drew) */
  | { kind: 'address' }
  /* the page travels to a place: the rail already says where to, and not the sections on the way */
  | { kind: 'travel'; to: Section | null; glide: boolean }
  /* the rail says the section read; follow: a travel has just ended, the address is brought to the section read */
  | { kind: 'reading'; glide: boolean; follow: boolean };
export const LANDED: Rail = { kind: 'reading', glide: false, follow: false };
export const ARRIVED: Rail = { kind: 'reading', glide: true, follow: true };

/* the section the rail says */
export function railAt(rail: Rail, read: Section | null | undefined, params: ProverParams): Section | null {
  switch (rail.kind) {
    case 'address':
      return params.section;
    case 'travel':
      return rail.to;
    case 'reading':
      return read === undefined ? params.section : read;
    default:
      return assertNever(rail);
  }
}
/* how the line under the tab moves to the section the rail says: it glides after a travel the reader asked for or a
   change of the section read, and is put there at once otherwise */
export const railMove = (rail: Rail): 'glide' | 'jump' => (rail.kind !== 'address' && rail.glide ? 'glide' : 'jump');

/* the section another prover's page opens at: the one read here, but not Criteria (each prover has its own rows) */
export const keptSection = (at: Section | null): Section | null => (at && at !== 'criteria' ? at : null);
