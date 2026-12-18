/* A part of the print of a full card (data-part): unprinted while the view shows other parts only (card.css keeps its
   place as bare stock), wiped in when it comes to be printed, under the foil when it is the part marked. */
import { type ReactNode, useRef } from 'react';
import { cx } from '../../lib/cx';
import {
  type FullSize,
  type Keep,
  type Mark,
  type PartName,
  printed,
  type Side,
  type Sided,
  type World,
} from '../model';
import { useWipeIn } from '../motion/print';

/* one side of a full card as it is printed: which parts are printed (keep), which one is pointed at (mark) */
export type Print = { w: World; item: Sided; size: FullSize; side: Side; keep: Keep; mark: Mark };

export function Part(props: { p: Print; name: PartName; className?: string; k?: string; children?: ReactNode }) {
  const { p, name, className, k, children } = props;
  const ref = useRef<HTMLSpanElement>(null);
  const on = printed(p.item, name, p.keep);
  useWipeIn(ref, on);
  const marked = p.mark.at === 'part' && p.mark.side === p.side && p.mark.part === name;
  return (
    <span
      ref={ref}
      className={cx(className, !on && 'is-unprinted', marked && 'is-marked') || undefined}
      data-part={name}
      data-k={k}
    >
      {children}
    </span>
  );
}
