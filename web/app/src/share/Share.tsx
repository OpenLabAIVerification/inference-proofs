/* The share picture of a prover's page (og:image): the prover's card cut wide, a ticket of 1200 by 630 on the night
   ground. The head holds the name, who publishes it and the standing. The band's label names the model and its
   figure gives the cost of proving one reply. The three figures and five criteria stand beside the band, with the
   site's mark and the release under the ticket. It follows the front of the card (card/model proverFront) and
   web/DEPTH.md, depth 0.

   Every size fitted here is in px, from the faces' table (lib/measure.ts), and is set as a custom property in a style
   attribute: the picture's document is painted once and never served (draw.tsx), so the pages' rule against style
   attributes does not reach it. make.ts holds each fit to what the browser drew before it paints. */
import type { CSSProperties } from 'react';
import { Ts } from '../card/faces/Ts';
import { edition, ink, proverFront, rungOf, type Sys, type World } from '../card/model';
import { line } from '../card/model/fit';
import type { Place, Publisher } from '../card/model/prover';
import type { Fig } from '../card/model/row';
import { em } from '../lib/measure';

/* the picture, in CSS px, and the pixels drawn for each */
export const SIZE = { width: 1200, height: 630, scale: 2 } as const;

/* The ticket's measures, which share.css reads as custom properties: its width, its side margin, the band's width,
   the gutter between the band and the list, the gap between the name and the standing; then the small size (labels,
   details, the chip), a unit's size, the smallest a cause is set, and the largest a name, the numeral, the words in
   its place, a figure and a criterion are set. */
const T = {
  wide: 1112,
  pad: 40,
  band: 624,
  gut: 34,
  gap: 56,
  small: 22,
  unit: 20,
  cause: 15,
  name: 130,
  lead: 190,
  nil: 96,
  fig: 46,
  row: 22,
} as const;
/* the small size's tracking (share.css .shr-lab), and the width of a line set in it, in px */
const TRACK = 0.035;
const small = (t: string): number => line(t, 800, TRACK) * T.small;
/* A publisher's mark as the picture draws it: the file inlined (the picture's document loads nothing but its faces,
   and its stamp then covers the mark) and its width over its height. An organisation's own, or GitHub's beside a
   person's account. */
export type Art = { src: string; ratio: number };
/* the mark's height and the account's size, in the small size (share.css .shr-pub-m, .shr-pub-gh, .shr-pub-h) */
const MARK = 0.92;
const GH = 1.06;
const HANDLE = 0.86;

function Pub({ pub, art }: { pub: Publisher; art: Art | null }) {
  if (pub.kind === 'person')
    return (
      <span className="shr-pub">
        {art ? <img className="shr-pub-gh" src={art.src} alt="" /> : null}
        <span className="shr-pub-h">{pub.handle}</span>
      </span>
    );
  return (
    <span className="shr-pub">
      {art ? <img className="shr-pub-m" src={art.src} alt="" /> : <span className="shr-d">{pub.name}</span>}
    </span>
  );
}
/* its width in px */
function pubWide(pub: Publisher | null, art: Art | null): number {
  if (!pub) return 0;
  if (pub.kind === 'person')
    return (art ? art.ratio * GH * T.small + 0.45 * T.small : 0) + em(pub.handle, 500, 'mono') * HANDLE * T.small;
  return art ? art.ratio * MARK * T.small : small(pub.name);
}

/* custom properties as a style: a number is a length in px, a string (the ink) is written as it is */
const set = (v: Record<`--${string}`, number | string>): CSSProperties =>
  Object.fromEntries(Object.entries(v).map(([k, x]) => [k, typeof x === 'number' ? `${+x.toFixed(2)}px` : x]));

function Rank({ place }: { place: Place }) {
  return (
    <span className="shr-rank shr-d">
      {place.word ? <b>{place.word}</b> : null}
      <span>{place.long}</span>
    </span>
  );
}
/* the width of the place (share.css .shr-rank) */
function rankWide(place: Place | null): number {
  if (!place) return 0;
  const box = place.word ? Math.max(1.36, em(place.word.toUpperCase(), 800) + 0.46) * T.small + 0.36 * T.small : 0;
  return box + small(place.long);
}

function Figure({ fig }: { fig: Fig }) {
  const v = fig.value;
  return (
    <span className="shr-fig">
      {v.at === 'nil' ? (
        <span className="shr-v is-nil">{v.words}</span>
      ) : (
        <span className="shr-v">
          {v.numeral}
          {v.unit ? <small>{v.unit}</small> : null}
        </span>
      )}
      <span className="shr-lab">{fig.label}</span>
    </span>
  );
}

export function Share({ w, s, art = null }: { w: World; s: Sys; art?: Art | null }) {
  const f = proverFront(w, s, 'hand');
  const st = f.standing;
  const p = f.proving;

  /* the head: the name takes the room the standing leaves, on one line (the chip and its gap: share.css .shr-chip,
     .shr-st) */
  const chip = (line(st.word, 800, 0.05) + 0.8) * T.small;
  const miss = st.passed ? 0 : small(st.detail);
  const standing = Math.max(pubWide(f.publisher, art) + (st.passed ? 0 : 22 + chip), rankWide(f.place), miss);
  const nameRoom = T.wide - 2 * T.pad - standing - T.gap;
  const ns = Math.min(T.name, nameRoom / em(f.name.text.toUpperCase()));

  /* the band: the numeral with its sign, or the words that stand where it would */
  const leadRoom = T.band - 2 * T.pad;
  const ls =
    p.at === 'figure'
      ? Math.min(T.lead, leadRoom / (em(p.numeral) + 0.38))
      : Math.min(T.nil, leadRoom / em(p.words.toUpperCase()));

  /* the list: three figures at one size, the criteria at one size, each the largest its widest line allows (a
     figure's column less its margin and some air, a row less its cell: share.css .shr-figs, .shr-fig, .shr-cr) */
  const side = T.wide - T.band - T.gut - T.pad;
  const column = side / 3.1 - 16 - 10;
  let fs: number = T.fig;
  for (const x of f.figs.items) {
    if (x.value.at !== 'figure') continue;
    const u = x.value.unit;
    const unit = u ? (em(u, 800) + u.length * 0.02 + 0.24) * T.unit : 0;
    fs = Math.min(fs, (column - unit) / em(x.value.numeral, 800));
  }
  const cause = f.figs.cause?.text ?? '';
  const cs = cause ? Math.max(T.cause, Math.min(T.small, side / line(cause, 800, TRACK))) : T.small;
  const widest = Math.max(...f.criteria.map((c) => line(c.name, 800, TRACK) + line(c.grade, 800, TRACK) + 0.8));
  const rs = Math.min(T.row, (side - 28) / widest);

  return (
    <div
      className="shr"
      style={set({
        '--m': ink(w, rungOf(w, s)),
        '--wide': T.wide,
        '--pad': T.pad,
        '--band': T.band,
        '--gut': T.gut,
        '--gap': T.gap,
        '--fd': T.small,
        '--fu': T.unit,
        '--ns': ns,
        '--ls': ls,
        '--fs': fs,
        '--cs': cs,
        '--rs': rs,
      })}
    >
      <div className="shr-tk">
        <div className="shr-hd">
          <span className="shr-name">{f.name.text}</span>
          <span className="shr-id">
            <span className="shr-st">
              {f.publisher ? <Pub pub={f.publisher} art={art} /> : null}
              {st.passed ? null : <span className="shr-chip is-hollow">{st.word}</span>}
            </span>
            {f.place ? <Rank place={f.place} /> : null}
            {st.passed ? null : <span className="shr-d">{st.detail}</span>}
          </span>
        </div>
        <div className="shr-bd">
          <div className={st.passed ? 'shr-field' : 'shr-field is-open'}>
            <span className="shr-lab is-wrap">{`${p.at === 'figure' ? p.before : p.noun} · ${f.on}`}</span>
            {p.at === 'figure' ? (
              <>
                <span className="shr-lead">
                  {p.numeral}
                  <span className="shr-x">×</span>
                </span>
                <span className="shr-after">
                  <span className="shr-lab">{p.after}</span>
                  {p.note ? <span className="shr-lab">{p.note}</span> : null}
                </span>
              </>
            ) : (
              <>
                <span className="shr-lead is-nil">{p.words}</span>
                <span className="shr-lab is-wrap">{p.cause}</span>
              </>
            )}
          </div>
          <div className="shr-side">
            <div className="shr-figs">
              {f.figs.items.map((x) => (
                <Figure key={x.k} fig={x} />
              ))}
              {cause ? <span className="shr-lab shr-cause">{cause}</span> : null}
            </div>
            <div className="shr-crit">
              {f.criteria.map((c) => (
                <span key={c.id} className="shr-cr">
                  <span className="shr-d">{c.name}</span>
                  <span className="shr-gr shr-d">{c.grade}</span>
                  <i className={`shr-cell ${c.ink}`} />
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
      <div className="shr-ft">
        <span className="shr-mark">
          <span>Inference</span>
          <Ts className="shr-ts" />
          <span>Proofs</span>
        </span>
        <span className="shr-stamp">
          <span>{edition(w)}</span>
          <span>{`data through ${w.ip.release.date}`}</span>
        </span>
      </div>
    </div>
  );
}
