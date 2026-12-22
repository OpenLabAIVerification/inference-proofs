/* Side by side: two cards and a ledger between them, one row a quantity, one unit a quantity. A place left empty is a
   list to choose from ('-' in the address); "Change prover" opens the list of every other prover (the other side's
   swaps the two); the two cards turn together (?back=1, f). A row is the same thing as a part of both cards: pointing
   at one marks the other.

   Layout: two cards in hand and a ledger between need room; when the ledger would have under 27.5rem the cards go
   above it in their small form. The CSS decides it (provers.css --provers-narrow), so the first frame is right at every
   size; what the view does differently in the small form (a click on a card opens its page, nothing is marked on a
   card, the list of Change opens down) reads the form back (./measure.ts useNarrow). */
import { getRouteApi } from '@tanstack/react-router';
import { useLayoutEffect, useRef, useState } from 'react';
import type { BoardSystem } from '../../app/board';
import { useKeys } from '../../app/keys';
import { back, go } from '../../app/nav';
import { frame } from '../../app/store';
import { type Side as CardSide, ink, useCardWorld } from '../../card';
import { TurnIcon } from '../../frame/pieces';
import { type SideParams, sideHref } from './def';
import { Ledger } from './Ledger';
import { useNarrow } from './measure';
import { useBefore } from './moves';
import { Top } from './parts';
import { ledgerRows } from './rows';
import { Slot } from './Slot';
import { type Forms, type Place, playSide, revealSide, sideBefore } from './sideMoves';

const route = getRouteApi('/side/{-$a}/{-$b}');
const rootApi = getRouteApi('__root__');
const other = (k: Place): Place => (k === 'a' ? 'b' : 'a');

/* the part marked on the cards, and the side each card is turned to to print it; it holds for the pair and the form it
   was marked on */
type Marking = { at: SideParams; narrow: boolean; part: string };

export function Side() {
  const { p } = route.useLoaderData();
  const { board: B } = rootApi.useLoaderData();
  const w = useCardWorld();
  const [from] = useState(() => frame().from);
  const root = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const led = useRef<HTMLTableElement>(null);
  const cards = useRef<Record<Place, Forms>>({ a: { hand: null, mini: null }, b: { hand: null, mini: null } });
  const narrow = useNarrow(inner);
  const sys = (k: Place): BoardSystem | null => {
    const id = p[k];
    return id ? B.system(id) : null;
  };
  const sa = sys('a');
  const sb = sys('b');
  const wantSide: CardSide = p.back ? 'back' : 'front';
  /* the address with a prover laid on one side: the other side's swaps */
  const to = (k: Place, id: string): string => {
    const o = { a: p.a, b: p.b };
    o[k] = id;
    if (o[other(k)] === id) o[other(k)] = p[k];
    return sideHref(o.a, o.b, p.back);
  };
  const turn = (): void => {
    go(sideHref(p.a, p.b, !p.back), { replace: true });
  };

  /* ---------- the part marked: the row with the keys' focus marks it on each card whose side up prints it; no card
     turns, and the pointer on a row does nothing ---------- */
  const [marked, setMarked] = useState<Marking | null>(null);
  const marking = marked && marked.at === p && marked.narrow === narrow ? marked : null;
  /* the part pointed at on a card, when the ledger has a row of it: the foil lies over it on the cards and on its row */
  const [pointed, setLit] = useState<{ narrow: boolean; part: string | null }>({ narrow, part: null });
  const lit = pointed.narrow === narrow ? pointed.part : null;
  const mark = (part: string | null): void => setMarked(part ? { at: p, narrow, part } : null);

  /* ---------- another pair: what was there, read before it is drawn again, then what changed plays ---------- */
  const change = useBefore(p, (was) => sideBefore(led.current, was, p));
  useLayoutEffect(() => {
    if (change && root.current) playSide({ root: root.current, led: led.current, b: change, cards: cards.current });
  }, [change]);
  /* the first drawing: revealed */
  useLayoutEffect(() => {
    if (root.current) revealSide(root.current, from);
  }, [from]);
  useKeys([
    [
      'f',
      () => {
        if (sa || sb) turn();
        return undefined;
      },
    ],
    [
      'Escape',
      () => {
        back();
        return undefined;
      },
    ],
  ]);

  /* ---------- the ledger: the rows take the keys from the first one again with other provers ---------- */
  const none = !sa && !sb;
  const rows = ledgerRows(B.ip, sa, sb);
  const [roving, setRoving] = useState<{ k: string; a: string | null; b: string | null } | null>(null);
  const tabbed = rows.filter((r) => r.kind === 'values').map((r) => r.k);
  const kept = roving && roving.a === p.a && roving.b === p.b && tabbed.includes(roving.k) ? roving.k : null;
  const rove = none ? (tabbed[0] ?? null) : (kept ?? tabbed[0] ?? null);
  const one = !!sa && !!sb && sa.rungRef === sb.rungRef;
  const slot = (k: Place, s: BoardSystem | null, o: BoardSystem | null) => (
    <Slot
      B={B}
      k={k}
      s={s}
      o={o}
      narrow={narrow}
      side={wantSide}
      markPart={marking?.part ?? lit}
      forms={cards.current[k]}
      onCard={(form, h) => {
        cards.current[k][form] = h;
      }}
      to={to}
      turn={turn}
      light={(part) => setLit({ narrow, part: part && rows.some((r) => r.part === part) ? part : null })}
    />
  );

  return (
    <div className="page provers provers-sidev" ref={root}>
      {/* the page's form is read here, from the page's width and the window's (provers.css --provers-narrow) */}
      <div className="provers-sidei" ref={inner}>
        <Top
          at={{ k: 'side' }}
          from={from}
          title={(h1) => (
            <h1 {...h1} className="h1">
              Compare
            </h1>
          )}
          before={
            <button
              type="button"
              className="btn provers-turn"
              hidden={none}
              aria-pressed={p.back ? 'true' : 'false'}
              onClick={turn}
            >
              <TurnIcon />
              <span>{sa && sb ? 'Flip both' : 'Flip card'}</span>
            </button>
          }
        />
        <div className="provers-pair">
          {slot('a', sa, sb)}
          <Ledger
            rows={rows}
            none={none}
            inkOf={one && sa ? ink(w, sa.rungRef) : null}
            lit={lit}
            rove={rove}
            onRove={(k) => setRoving({ k, a: p.a, b: p.b })}
            mark={mark}
            tableRef={led}
          />
          {slot('b', sb, sa)}
        </div>
      </div>
    </div>
  );
}
