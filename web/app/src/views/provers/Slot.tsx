/* Side by side, a place: a card and its two buttons, or the list to choose from. The card is drawn in hand and as a
   small card: the CSS shows the small one when the window has no room for two cards in hand beside the ledger
   (provers.css --provers-narrow), so the first frame is right at every size. */
import { Fragment, useLayoutEffect, useRef } from 'react';
import { prover } from '../../app/addr';
import type { Board, BoardSystem } from '../../app/board';
import { go } from '../../app/nav';
import { Card, type CardHandle, type Side as CardSide } from '../../card';
import { shortModel } from '../../card/model';
import { A } from '../../frame/link';
import { CriteriaCard, ProverCard } from '../../frame/ProverCard';
import { type Option, usePicker } from './Picker';
import { Chev } from './parts';
import { type Forms, type Place, shownCard, unkeyHidden } from './sideMoves';

/* the models, the one of the prover already laid first: its neighbours on the same model are the ones a reader compares */
function rungsFirst(B: Board, id: string | null) {
  const x = id ? B.system(id) : null;
  return x ? [x.rungRef, ...B.rungs.filter((r) => r !== x.rungRef)] : B.rungs;
}

export function Slot({
  B,
  k,
  s,
  o,
  narrow,
  side,
  markPart,
  forms,
  onCard,
  to,
  turn,
  light,
}: {
  B: Board;
  k: Place;
  s: BoardSystem | null;
  /* the prover of the other place */
  o: BoardSystem | null;
  narrow: boolean;
  side: CardSide;
  markPart: string | null;
  /* the two forms of its card, as drawn last (the one shown travels) */
  forms: Forms;
  onCard: (form: keyof Forms, h: CardHandle | null) => void;
  to: (k: Place, id: string) => string;
  turn: () => void;
  light: (part: string | null) => void;
}) {
  if (!s) return <Choose B={B} k={k} o={o} to={to} />;
  return (
    <div className="provers-slot" data-slot={k}>
      {/* the card in hand: a click turns it, one on a criterion opens it; in the small form, a small card that opens its page */}
      <CriteriaCard
        system={s}
        size="hand"
        side={side}
        mark={narrow ? null : markPart}
        open={false}
        ref={(h: CardHandle | null) => {
          onCard('hand', h);
        }}
        onClick={() => turn()}
        onPart={(part) => light(part)}
      />
      <ProverCard
        system={s}
        size="mini"
        open={false}
        ref={(h: CardHandle | null) => {
          onCard('mini', h);
        }}
        onClick={(e) => go(prover(s.id), { from: e.currentTarget })}
      />
      <div className="provers-acts">
        <A
          className="btn provers-open"
          href={prover(s.id)}
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
            e.preventDefault();
            e.stopPropagation();
            go(prover(s.id), { from: shownCard(forms)?.el ?? null });
          }}
        >
          {`Open ${s.name}`}
        </A>
        {B.systems.length > 1 ? <Change B={B} k={k} s={s} o={o} narrow={narrow} to={to} /> : null}
      </div>
    </div>
  );
}

/* "Change prover": the list of every other prover, the model of the other side first (the other side's swaps) */
function Change({
  B,
  k,
  s,
  o,
  narrow,
  to,
}: {
  B: Board;
  k: Place;
  s: BoardSystem;
  o: BoardSystem | null;
  narrow: boolean;
  to: (k: Place, id: string) => string;
}) {
  const pk = usePicker({
    options: () =>
      rungsFirst(B, o?.id ?? s.id).flatMap((r): Option[] => {
        const list = r.systems.map((x) => B.system(x.id)).filter((x): x is BoardSystem => !!x && x.id !== s.id);
        if (!list.length) return [];
        return [
          { kind: 'group', name: shortModel(r.model) },
          ...list.map(
            (x): Option => ({
              kind: 'item',
              id: x.id,
              on: false,
              node: <Card kind="prover" data={x} size="mini" live={false} />,
            }),
          ),
        ];
      }),
    onPick: (id) => go(to(k, id)),
    cards: true,
    up: () => !narrow,
    label: 'Change prover',
  });
  return (
    <span className="provers-pick">
      <button type="button" className="btn provers-change" data-pick={k} {...pk.button}>
        Change prover
        <Chev />
      </button>
      {pk.list}
    </span>
  );
}

/* a place still to fill: every prover but the other side's, in small cards under their models. The first place to fill
   takes the cards of the table (each travels to its small card here, and home again) */
function Choose({ B, k, o, to }: { B: Board; k: Place; o: BoardSystem | null; to: (k: Place, id: string) => string }) {
  const lo = useRef<HTMLDivElement>(null);
  /* the cards keyed: the first place's, or the second's once the first holds a prover */
  const keys = k === 'a' || !!o;
  useLayoutEffect(() => {
    if (lo.current) unkeyHidden(lo.current);
  });
  return (
    <div className="provers-slot is-empty" data-slot={k}>
      <div className="provers-choose empty">
        <span className="d">{k === 'b' || o ? 'Choose a second prover' : 'Choose a prover'}</span>
        <div className="provers-lo scroll" ref={lo}>
          {rungsFirst(B, o?.id ?? null).map((r) => {
            const l = r.systems.map((x) => B.system(x.id)).filter((x): x is BoardSystem => !!x && x.id !== o?.id);
            return l.length ? (
              <Fragment key={r.id}>
                <div className="provers-lg label">{shortModel(r.model)}</div>
                {l.map((x) => (
                  <Card
                    key={x.id}
                    kind="prover"
                    data={x}
                    size="mini"
                    data-key={keys ? `card:${x.id}` : undefined}
                    onClick={(e) => go(to(k, x.id), { from: e.currentTarget })}
                  />
                ))}
              </Fragment>
            ) : null;
          })}
        </div>
      </div>
    </div>
  );
}
