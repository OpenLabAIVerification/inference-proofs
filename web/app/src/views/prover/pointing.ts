/* Where a part of the card is drawn on the page (with dom.ts, the only modules of the prover page that read the DOM). */
import type { Section } from './def';
import { secOf } from './dom';

/* a part the card leads to: the first one drawn on the page, and the section it is (or is in) */
export function partOn(
  sheet: HTMLElement,
  part: string,
): { el: HTMLElement; section: Section | null; whole: boolean } | null {
  const el = [...sheet.querySelectorAll<HTMLElement>(`[data-part="${part}"]`)].find(
    (n) => n.offsetParent !== null && !n.closest('[hidden]'),
  );
  if (!el) return null;
  const sec = el.closest<HTMLElement>('.prover-sec');
  return { el, section: sec ? secOf(sec) : null, whole: sec === el };
}
