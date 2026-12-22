/* The card held beside the data sheet, with its two buttons: turn it over, see it side by side. The card is the landing
   place of a card's flight from the table (data-key="card:<id>", in place from the page's first drawing);
   pointing at a part of it that is on the page lays a foil over it and lights that part's rows there (onPart), a click
   on it leads there (onClick), and a click on an earlier version's last line leads to the current one. Pointing at the page marks nothing on the card. */
import type { MouseEvent, Ref } from 'react';
import { prover, side as sideAddr } from '../../app/addr';
import type { BoardSystem } from '../../app/board';
import { A } from '../../frame/link';
import { ProverCard } from '../../frame/ProverCard';
import { TurnIcon } from '../../frame/pieces';

export function Held({
  s,
  back,
  mark,
  onPart,
  onCard,
  onTurn,
  acts,
  any,
}: {
  s: BoardSystem;
  back: boolean;
  mark: string | null;
  onPart: (part: string | null) => void;
  onCard: (e: MouseEvent<HTMLElement>) => void;
  onTurn: () => void;
  acts: Ref<HTMLDivElement>;
  /* another prover on the board: side by side has someone to show */
  any: boolean;
}) {
  const others = s.rungRef.systems.filter((x) => x.id !== s.id);
  const sib = others.length === 1 ? others[0] : undefined;
  return (
    <>
      <ProverCard
        system={s}
        size="hand"
        open={false}
        side={back ? 'back' : 'front'}
        mark={mark}
        onPart={onPart}
        onClick={onCard}
        partHref={(part) => (part === 'version' && s.newer ? prover(s.newer.id) : null)}
        data-autofocus=""
      />
      <div className="prover-acts" ref={acts}>
        <button className="btn" type="button" data-turn="" aria-pressed={back} onClick={onTurn}>
          <TurnIcon />
          <span>Flip card</span>
        </button>
        <A className="btn" data-pair="" hidden={!any} href={sideAddr(s.id, sib ? sib.id : null)}>
          {sib ? `Compare with ${sib.name}` : 'Compare'}
        </A>
      </div>
    </>
  );
}
