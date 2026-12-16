/* The foil of a marked part (card/Foil.tsx) fades in when it is drawn; nothing moves on a screen put back. Its place is
   the style sheet's. */
import { type RefObject, useLayoutEffect } from 'react';
import { arrive, release, SWAP } from '../../app/spring';
import { frame } from '../../app/store';

export function useFoilIn(ref: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const foil = ref.current;
    if (!foil || frame().still) return;
    arrive(foil, { o: 0 }, { feel: SWAP, slot: 'fade' });
    return () => void release(foil, 'fade');
  }, [ref]);
}
