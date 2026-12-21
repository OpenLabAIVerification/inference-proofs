/* What a view asks of a card, as types that hold only the cards there are: a small card (mini, plate) has one face and
   no parts, so no side, nothing shown or marked and no part to tell; a pile has a front only; a picture of a card
   (live false) tells no part. The card reads the props as a Sheet: what it prints, at which size, on which side. */
import type { HTMLAttributes, ReactNode, Ref } from 'react';
import type { CardHandle } from './handle';
import {
  type FullSize,
  type Item,
  isSmall,
  type Keep,
  type Kind,
  type Mark,
  markOf,
  type Pile,
  type Side,
  type Sided,
  type Size,
  type SmallSize,
  type World,
} from './model';

/* What a view sets on the card beside its print. The card itself takes its classes, its data-* attributes (data-key
   and the view's own), the clicks and the pointer (a click on the control reaches the card), aria-hidden (a card
   shown only as a picture) and inert (a card on its way out). Its control takes the place in the tab order (-1 leaves it out) and data-autofocus (the
   frame's first focus on a screen, frame/arrival.ts). */
type Host = Pick<HTMLAttributes<HTMLElement>, 'className' | 'onClick' | 'onPointerDown' | 'onAuxClick' | 'inert'> & {
  'aria-hidden'?: 'true';
  tabIndex?: -1;
  'data-autofocus'?: '';
  ref?: Ref<CardHandle>;
  /* the view's own links to parts of the card (card.css .ipc-go), after its control */
  children?: ReactNode;
};
/* the part under the pointer, or null; told only after the pointer has really moved over the card */
export type PartListener = (part: string | null, side: Side) => void;

type Show = readonly string[] | null | undefined;
type NoPrint = { side?: never; show?: never; mark?: never };
/* answers the pointer and takes the keys (the default), or a picture of a card (tabIndex -1) */
type Answering = { live?: true; onPart?: PartListener };
type Picture = { live: false; onPart?: never };
type Quiet = { live?: boolean; onPart?: never };
type Printed = {
  size?: FullSize;
  side?: Side;
  /* print only these parts; null prints all */
  show?: Show;
  /* the part under a foil; null lets go. A part on the side turned away is not marked */
  mark?: string | null;
};
type Shape<I extends Item> =
  | (I extends Sided ? Printed & (Answering | Picture) : { size?: FullSize } & NoPrint & Quiet)
  | ({ size: SmallSize } & NoPrint & Quiet);

/* the props of a card of one kind, without its record (a view that draws one kind: frame/ProverCard.tsx) */
export type CardOptions<K extends Kind> = Host & Shape<Extract<Item, { kind: K }>>;
/* a full card that answers the pointer, printed on both sides */
export type FullCardOptions = Host & Printed & Answering;
export type CardProps = { [K in Kind]: Extract<Item, { kind: K }> & CardOptions<K> }[Kind];

/* the card as it prints: small, a pile, or a card printed on both sides */
export type Sheet =
  | { form: 'small'; item: Item; size: SmallSize }
  | { form: 'pile'; pile: Pile; size: FullSize }
  | { form: 'sided'; item: Sided; size: FullSize; side: Side; keep: Keep; mark: Mark };

/* what the card prints, from its record and the props of its shape (the types allow only the cards there are) */
export function sheetOf(
  w: World,
  item: Item,
  o: {
    size?: Size | undefined;
    side?: Side | undefined;
    show?: Show;
    mark?: string | null | undefined;
  },
): Sheet {
  const size = o.size ?? 'table';
  if (isSmall(size)) return { form: 'small', item, size };
  if (item.kind === 'pile') return { form: 'pile', pile: item.data, size };
  const side = o.side ?? 'front';
  const keep = o.show == null ? null : new Set(o.show);
  return {
    form: 'sided',
    item,
    size,
    side,
    keep,
    mark: markOf(w, item, size, side, o.mark ?? null),
  };
}
