/* The mark of a card: a foil laid over the marked part by the style sheet (card.css .ipc-foil, anchor positioning) from
   the first frame. It is the part's own: it comes with the part, fading in, and goes with it. */
import { useRef } from 'react';
import { useFoilIn } from './motion/foil';

export function Foil() {
  const ref = useRef<HTMLSpanElement>(null);
  useFoilIn(ref);
  return <span ref={ref} className="ipc-foil" aria-hidden="true" />;
}
