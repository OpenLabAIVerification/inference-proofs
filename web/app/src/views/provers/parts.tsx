/* The pieces the five Provers views share: the head of the place with its three layouts, a model's band, a figure
   missing, the chevron of a picker. */
import { getRouteApi } from '@tanstack/react-router';
import type { ReactNode } from 'react';
import { useFrame } from '../../app/store';
import { shortModel } from '../../card/model';
import { A } from '../../frame/link';
import { vars } from '../../lib/vars';
import { axesCanon, sideHref } from './def';
import { famOf } from './model';

const rootApi = getRouteApi('__root__');

/* ---------- the chevron of a picker (this place's); the turn, the arrows and the way out are the frame's ---------- */
export function Chev() {
  return (
    <svg className="provers-chev" viewBox="0 0 14 9" aria-hidden="true">
      <path d="M1.2 1.4 7 7.2l5.8-5.8" fill="none" stroke="currentColor" strokeWidth="2" />
    </svg>
  );
}

/* a figure the board does not hold, in words */
export function NilFig({ word }: { word: string }) {
  return (
    <span className="fig is-nil">
      <b>{word}</b>
    </span>
  );
}

/* a model's band: its name in its ink, a link to its card */
export function ModelBand({ id, model, keyed }: { id: string; model: string; keyed: boolean }) {
  return (
    <A className="provers-band inkband" href={`/m/${id}`} data-key={keyed ? `model:${id}` : undefined}>
      {shortModel(model)}
    </A>
  );
}

/* a class that sets a model's ink */
export const inked = (m: string): string => vars({ '--m': m });

/* ---------- the three layouts of the table: one control, always in the same place ---------- */
export type Seg = 'home' | 'axes' | 'side';
/* the layout a view shows; the axes with the address of the two measures drawn */
export type Shown = { k: 'home' } | { k: 'side' } | { k: 'axes'; address: string };
type H1Props = { tabIndex: -1; 'data-autofocus'?: '' };
function SegLink({ k, at, here, to, children }: { k: Seg; at: Seg; here: boolean; to: string; children: string }) {
  return (
    <A
      className="btn"
      href={to}
      data-seg={k}
      aria-current={k === at ? 'page' : undefined}
      data-autofocus={k === at && here ? '' : undefined}
    >
      {children}
    </A>
  );
}
export function Top({
  at,
  from,
  title,
  under,
  before,
  after,
}: {
  at: Shown;
  /* the address left when the view was mounted */
  from: string | null;
  /* the title, given the h1's own attributes */
  title: (h1: H1Props) => ReactNode;
  under?: ReactNode;
  before?: ReactNode;
  after?: ReactNode;
}) {
  /* the reader came by this control: the focus stays on it */
  const f = famOf(from);
  const here = f === 'axes' || f === 'side';
  /* Plot leads to the axes shown, else to the axes last drawn, else to the first */
  const { board: B } = rootApi.useLoaderData();
  const last = useFrame((s) => s.axes);
  const axes = at.k === 'axes' ? at.address : (last ?? axesCanon({ x: 'size', y: 'total' }));
  /* two provers, never two versions of one */
  const [s0, s1] = B.systems.filter((s) => !s.newer);
  const sideTo = s0 && s1 ? sideHref(s0.id, s1.id, false) : '/side';
  /* Compare's two views switch here; the ladder is Provers alone */
  const compare = at.k === 'axes' || at.k === 'side';
  return (
    <header className="provers-top">
      <div className="provers-ttl">
        {title(here ? { tabIndex: -1 } : { tabIndex: -1, 'data-autofocus': '' })}
        {under}
      </div>
      <div className="provers-ctl">
        {before}
        {compare ? (
          <nav className="seg provers-seg" aria-label="Compare">
            <SegLink k="axes" at={at.k} here={here} to={axes}>
              Plot
            </SegLink>
            <SegLink k="side" at={at.k} here={here} to={sideTo}>
              Versus
            </SegLink>
          </nav>
        ) : null}
        {after}
      </div>
    </header>
  );
}
