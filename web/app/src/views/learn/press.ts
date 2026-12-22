/* The press of Learn: how a step prints its part on the card. A motion module, beside the app's engine (app/spring.ts):
   it alone of the view touches the card's nodes, writes their style and adds what flies over the page. A part is laid
   by a wipe with the press's head on its edge; the thing the step names leaves its sentence and lands on its place on
   the card at that place's size; on a phone the card's small form takes the print.

   One press a mounted walk (usePress): it keeps what it added to the page and takes it all away when the screen
   changes (settle) and when the walk goes away. */
import { type MouseEvent, useEffect, useState } from 'react';
import { roll } from '../../app/motion';
import { arrive, FADE, hold, release, SWAP, spring, wipe as wipeOpen } from '../../app/spring';
import { type CardHandle, partClicked } from '../../card';
import { reduced } from '../../lib/media';
import { type Box, type Flight, flightOf, flightOnto, fly, restRect } from './fly';
import { oneColumn } from './focus';

/* the walk's places the press reads: the card's button, the text under the drawing, the phone's foot */
export type Places = {
  root: HTMLElement | null;
  card: HTMLElement | null;
  below: HTMLElement | null;
  strip: HTMLElement | null;
  nav: HTMLElement | null;
};

const setStyle = (el: HTMLElement | SVGElement, k: string, v: string): void => {
  el.style.setProperty(k, v);
};

export type Press = {
  /* takes away what flies and what waits for it, and the heads */
  settle(): void;
  /* the card wipes in a part that arrives: the steps lay their own, and a screen put back shows it at once */
  noWipe(card: HTMLElement | null): void;
  /* one step forward: the part is laid, its figure flies to it (or to the small card on a phone); the time until the
     part is pointed at */
  print(p: Places, part: string, also: readonly string[], side: 'front' | 'back', turned: boolean): number;
  /* the parts of the card a step has not printed, from the foot of the side up */
  unprintOrder(card: HTMLElement | null, keep: ReadonlySet<string>, side: 'front' | 'back'): string[];
  /* the step's figure rolls from the one it showed for another prover */
  rollHero(below: HTMLElement | null, from: string): void;
};

function createPress(): Press {
  const ghosts = new Set<HTMLElement>();
  const heads = new Set<HTMLElement>();
  const waiting = new Set<Element>();

  /* a part is laid: a wipe with the press's head on its edge, both drawn from one spring */
  function lay(card: HTMLElement, node: HTMLElement): void {
    release(node, 'wipe');
    if (reduced()) return;
    const face = node.closest<HTMLElement>('.ipc-face');
    const wd = node.offsetWidth;
    let h: HTMLElement | null = null;
    if (face && wd) {
      const a = restRect(card, face);
      const b = restRect(card, node);
      h = document.createElement('span');
      h.className = 'learn-head-pass';
      h.setAttribute('aria-hidden', 'true');
      setStyle(h, 'left', `${b.left - a.left}px`);
      setStyle(h, 'top', `${b.top - a.top}px`);
      setStyle(h, 'height', `${b.height}px`);
      face.append(h);
      heads.add(h);
    }
    const head = h;
    const gone = (): void => {
      if (!head) return;
      head.remove();
      heads.delete(head);
    };
    const was = node.style.clipPath;
    const run = spring(node, 'wipe', {
      from: { w: 100 },
      to: { w: 0 },
      feel: FADE,
      precision: { w: 0.1 },
      write: (v) => {
        const { w = 0 } = v;
        setStyle(node, 'clip-path', `inset(0 ${w.toFixed(2)}% 0 0)`);
        if (!head) return;
        /* the head rides the edge, and is gone as the edge reaches the end */
        const p = 1 - w / 100;
        setStyle(head, 'transform', `translateX(${(wd * p).toFixed(2)}px)`);
        setStyle(head, 'opacity', Math.min(1, Math.max(0, (1 - p) * 10)).toFixed(3));
      },
      end: () => {
        setStyle(node, 'clip-path', was);
        if (!node.getAttribute('style')) node.removeAttribute('style');
        gone();
      },
    });
    if (!run) gone();
  }

  /* the small card takes the print: the band wiped in, or the slot lit in the model's ink; where the figure lands */
  function stripPrint(p: Places, part: string): Element | null {
    const s = p.strip;
    if (!s || s.hidden || !oneColumn()) return null;
    const mini = s.querySelector('.learn-stripc .ipc');
    const slot = s.querySelector('.learn-slot');
    const own = { proving: '.ipc-mn', standing: '.ipc-chip' }[part];
    const self = own ? (mini?.querySelector(own) ?? null) : null;
    if (part === 'proving') {
      const mf = mini?.querySelector('.ipc-mf');
      if (mf instanceof HTMLElement) wipeOpen(mf);
    } else if (!self && slot instanceof HTMLElement && slot.firstChild && p.root && !reduced()) {
      /* the slot lit in the model's ink, which fades from it */
      const lit = getComputedStyle(p.root).getPropertyValue('--m') || '#fff';
      const was = slot.style.backgroundColor;
      spring(slot, 'lit', {
        from: { p: 1 },
        to: { p: 0 },
        feel: FADE,
        write: (v) => {
          const { p = 0 } = v;
          setStyle(slot, 'background-color', `color-mix(in srgb, ${lit} ${(p * 100).toFixed(2)}%, transparent)`);
        },
        end: () => {
          setStyle(slot, 'background-color', was);
          if (!slot.getAttribute('style')) slot.removeAttribute('style');
        },
      });
    }
    return self ?? slot?.querySelector('b') ?? null;
  }

  /* one thing travels: its place is held unseen until it lands, and the two change over there */
  function land(p: Places, fl: Flight, wait: Element, on: Element, to: Box): void {
    if (!(wait instanceof HTMLElement || wait instanceof SVGElement)) return;
    hold(wait, { o: 0 });
    waiting.add(wait);
    const flown = fly(p, fl, to, on, ghosts, () => {
      waiting.delete(wait);
      arrive(wait, { o: 0 }, { feel: SWAP });
    });
    if (!flown) {
      release(wait, 'pose');
      waiting.delete(wait);
    }
  }

  const partOf = (card: HTMLElement | null, side: string, part: string): HTMLElement | null =>
    card?.querySelector<HTMLElement>(`.ipc-${side} [data-part="${CSS.escape(part)}"]`) ?? null;

  return {
    settle() {
      for (const g of ghosts) {
        release(g, 'x');
        release(g, 'fade');
        if (g.firstElementChild) release(g.firstElementChild, 'y');
        g.remove();
      }
      ghosts.clear();
      for (const h of heads) h.remove();
      heads.clear();
      for (const w of waiting) release(w, 'pose');
      waiting.clear();
    },
    noWipe(card) {
      for (const n of card?.querySelectorAll('[data-part]') ?? []) release(n, 'wipe');
    },
    print(p, part, also, side, turned) {
      const card = p.card;
      const node = partOf(card, side, part);
      const fl = flightOf(p.below, node);
      if (card && node) lay(card, node);
      for (const pp of also) {
        const n = partOf(card, side, pp);
        if (card && n && !node?.contains(n)) lay(card, n);
      }
      const slot = stripPrint(p, part);
      if (oneColumn()) {
        const cell = fl?.rect && slot?.parentNode instanceof Element ? slot.parentNode.querySelector('.cell') : null;
        const r = (cell ?? slot)?.getBoundingClientRect();
        /* a passed card prints no standing, its small card does: the word lands there all the same */
        const to = fl ?? (part === 'standing' && slot ? flightOnto(p.below, slot) : null);
        if (to && slot && r?.width) land(p, to, slot, slot, r);
      } else if (fl && card && fl.dst instanceof HTMLElement) land(p, fl, fl.wait, fl.dst, restRect(card, fl.dst));
      if (turned) return 420;
      return fl?.rect ? 220 : 320;
    },
    unprintOrder(card, keep, side) {
      if (!card) return [];
      const all = [...card.querySelectorAll<HTMLElement>('[data-part]')].map((n) => n.dataset['part'] ?? '');
      const extra = [...new Set(all)].filter((pp) => pp && !keep.has(pp) && !/^(criteria|checks)$/.test(pp));
      const y = (pp: string): number => {
        const n = partOf(card, side, pp);
        return n ? restRect(card, n).top : -1;
      };
      return extra.filter((pp) => y(pp) >= 0).sort((a, b) => y(b) - y(a));
    },
    rollHero(below, from) {
      const el = below?.querySelector<HTMLElement>('.learn-hero:not(.is-nil):not(.is-word) .fig b');
      if (!el) return;
      const to = el.textContent ?? '';
      if (to === from) return;
      el.textContent = from;
      roll(el, to);
    },
  };
}

/* the part of the card a click landed on, when the step has printed it */
export function printedPartAt(e: MouseEvent<HTMLElement>): string | null {
  const part = partClicked(e);
  return part && !part.classList.contains('is-unprinted') ? (part.dataset['part'] ?? null) : null;
}

/* the part a part of the card is printed in (a row of the checks in the checks), or null */
export function enclosing(card: CardHandle | null, part: string | null): string | null {
  const n = part ? card?.part(part, true) : null;
  return n?.parentElement?.closest('[data-part]')?.getAttribute('data-part') ?? null;
}

/* the press of a mounted walk: what it added is taken away when the walk goes away */
export function usePress(): Press {
  const [press] = useState(createPress);
  useEffect(() => () => press.settle(), [press]);
  return press;
}

/* a drawing whose entrance plays again: its style is computed at rest first, so the classes that play it start anew */
export function restart(el: HTMLElement | null): void {
  void el?.offsetWidth;
}
