/* A figure's flight from its sentence to its place on the card: part of the press (press.ts), the motion module of
   Learn. A copy of the figure runs along its own baseline, then rises to the place at that place's size; the copy is
   added to the page over everything and taken away as it lands. */
import { type Feel, MOVE, SWAP, spring } from '../../app/spring';
import { frame } from '../../app/store';
import { reduced } from '../../lib/media';
import { floorOf } from './focus';
import type { Places } from './press';

export type Box = { left: number; top: number; width: number; height: number };
/* what leaves the sentence (src, inside box) and where it lands (dst, wait: the node hidden until it lands); rect: a
   state's cell, which takes the cell's own shape, not its figure's proportions */
export type Flight = { src: Element; box: Element; dst: Element; wait: Element; rect: boolean };
/* a figure on its way to the card runs along its baseline first, then rises: its rise is a softer spring than its run,
   and leaves 50 ms later */
const RISE: Feel = { frequency: 0.2, damping: 1 };

const setStyle = (el: HTMLElement | SVGElement, k: string, v: string): void => {
  el.style.setProperty(k, v);
};

/* where a node of the card stands once the card is at rest, whatever its turn is doing: from the layout */
export function restRect(card: HTMLElement, n: HTMLElement): Box {
  const r = card.getBoundingClientRect();
  let x = 0;
  let y = 0;
  for (let e: Element | null = n; e instanceof HTMLElement && e !== card && card.contains(e); e = e.offsetParent) {
    x += e.offsetLeft;
    y += e.offsetTop;
  }
  return { left: r.left + x, top: r.top + y, width: n.offsetWidth, height: n.offsetHeight };
}

/* what leaves the sentence, and where it lands on the card: a numeral on its numeral, a state's cell on the row's cell */
export function flightOf(below: HTMLElement | null, node: HTMLElement | null): Flight | null {
  const f = below?.querySelector('[data-fly]');
  if (!f || !node) return null;
  const cellEl = f.querySelector('.cell,.learn-cell');
  if (cellEl && node.classList.contains('ipc-cr')) {
    const dd = node.querySelector('.ipc-cell');
    return dd ? { src: cellEl, box: cellEl, dst: dd, wait: dd, rect: true } : null;
  }
  const num = f.querySelector('.fig b');
  if (!num) return null;
  const dd =
    node.querySelector('.ipc-lead:not(.is-nil) .ipc-roll') ??
    node.querySelector('.ipc-v .ipc-roll') ??
    node.querySelector('.ipc-chip');
  if (!dd) return null;
  return { src: num, box: f, dst: dd, wait: dd.closest('.ipc-lead,.ipc-v') ?? dd, rect: false };
}

/* the word of this step flown onto a place the card it is read from does not print (a passed card's standing, which
   the small card of a phone's strip prints as its chip) */
export function flightOnto(below: HTMLElement | null, dst: Element): Flight | null {
  const f = below?.querySelector('[data-fly]');
  const num = f?.querySelector('.fig b');
  return f && num ? { src: num, box: f, dst, wait: dst, rect: false } : null;
}

const typeSize = (e: Element): number => Number.parseFloat(getComputedStyle(e).fontSize);

/* the thing of this step leaves its sentence and lands on its place on the card (dst, the box of `on`), at that place's
   size: it runs along its own baseline first, then rises. A numeral lands digit on digit at the size of the type there:
   the card rounds it, so its two texts differ in width. `landed` is called as it is all but there (the copy and its place then change
   over). False: no flight (the part is printed in place) */
export function fly(
  p: Places,
  fl: Flight,
  dst: Box,
  on: Element,
  ghosts: Set<HTMLElement>,
  landed: () => void,
): boolean {
  const r = p.root;
  if (reduced() || frame().still || !fl.src.isConnected || !r) return false;
  const box = fl.box;
  const a = box.getBoundingClientRect();
  const A0 = fl.src.getBoundingClientRect();
  if (!A0.width || !dst.width) return false;
  /* both ends are in sight, under the bar: else there is no flight and the part is printed in place */
  const bar = document.getElementById('bar');
  const lo = bar ? Math.max(0, bar.getBoundingClientRect().bottom) : 0;
  const seen = (q: Box, bottom: number): boolean =>
    q.top >= lo - 1 && q.top + q.height <= bottom + 1 && q.left >= -1 && q.left + q.width <= innerWidth + 1;
  if (!seen(A0, floorOf(p.nav, p.strip)) || !seen(dst, innerHeight)) return false;
  const gh = document.createElement('span');
  gh.className = 'learn-ghost';
  gh.setAttribute('aria-hidden', 'true');
  const inn = document.createElement('span');
  inn.className = 'learn-gin';
  gh.append(inn);
  const cs = getComputedStyle(box);
  const copy = (cls: string): HTMLElement | null => {
    const k = box.cloneNode(true);
    if (!(k instanceof HTMLElement)) return null;
    k.removeAttribute('data-fly');
    k.classList.add(cls);
    /* the copy fills the ghost, whatever its own place in the text was */
    for (const [prop, v] of [
      ['position', 'absolute'],
      ['left', '0'],
      ['top', '0'],
      ['width', '100%'],
      ['height', '100%'],
      ['margin', '0'],
    ] as const)
      setStyle(k, prop, v);
    inn.append(k);
    return k;
  };
  const g1 = copy('learn-g1');
  const g2 = fl.rect ? null : copy('learn-g2');
  for (const [k, v] of [
    ['left', `${a.left}px`],
    ['top', `${a.top}px`],
    ['width', `${a.width}px`],
    ['height', `${a.height}px`],
    ['font', cs.font],
    ['font-stretch', cs.fontStretch],
    ['letter-spacing', cs.letterSpacing],
    ['opacity', '0'],
  ] as const)
    setStyle(gh, k, v);
  r.append(gh);
  ghosts.add(gh);
  const kx = dst.width / A0.width;
  const ky = dst.height / A0.height;
  const numeral = !fl.rect && /^\d/.test(on.textContent ?? '');
  const scale = numeral ? typeSize(on) / typeSize(fl.src) : Math.min(kx, ky);
  const k = fl.rect ? null : scale;
  const sx = k ?? kx;
  const sy = k ?? ky;
  const ox = A0.left - a.left;
  const oy = A0.top - a.top;
  const dx = dst.left + (numeral ? 0 : (dst.width - sx * A0.width) / 2) - a.left - sx * ox;
  const dy = dst.top + (dst.height - sy * A0.height) / 2 - a.top - sy * oy;
  /* the copy is not seen while it lies on the figure it copies: it shows once its path has taken it clear of it (or
     half way up); white as it leaves, the card's black as it lands (g1 gives way to g2 as it rises) */
  const own = (fl.src.closest('.fig') ?? fl.src).getBoundingClientRect();
  const far = Math.max(Math.abs(dx), Math.abs(dy));
  let x = 0;
  let y = 0;
  let up = 0;
  let opacity = 0;
  let shown = false;
  let there = false;
  if (g2) setStyle(g2, 'opacity', '0');
  const gone = (): void => {
    gh.remove();
    ghosts.delete(gh);
  };
  const fade = (from: number, to: number, end?: () => void): void => {
    spring(gh, 'fade', {
      from: { o: from },
      to: { o: to },
      feel: SWAP,
      write: (v) => {
        const { o = to } = v;
        opacity = o;
        setStyle(gh, 'opacity', opacity.toFixed(4));
      },
      end: () => end?.(),
    });
  };
  const step = (): void => {
    if (!shown && (Math.abs(x) > own.width || Math.abs(y) > own.height || up >= 0.5)) {
      shown = true;
      fade(0, 1);
    }
    if (g1 && g2) {
      const q = Math.min(1, Math.max(0, (up - 0.35) / 0.5));
      setStyle(g1, 'opacity', (1 - q).toFixed(3));
      setStyle(g2, 'opacity', q.toFixed(3));
    }
    if (!there && Math.max(Math.abs(dx - x), Math.abs(dy - y)) <= Math.max(1, 0.03 * far) && up >= 0.97) {
      there = true;
      fade(opacity, 0, gone);
      landed();
    }
  };
  const run = spring(gh, 'x', {
    from: { x: 0 },
    to: { x: dx },
    feel: MOVE,
    write: (v) => {
      ({ x = dx } = v);
      setStyle(gh, 'transform', `translateX(${x.toFixed(3)}px)`);
      step();
    },
  });
  spring(inn, 'y', {
    from: { y: 0, sx: 1, sy: 1 },
    to: { y: dy, sx, sy },
    feel: RISE,
    delay: 50,
    write: (v) => {
      ({ y = dy } = v);
      const { sx: vx = sx, sy: vy = sy } = v;
      /* how far up it has risen: by its height, or by its size where it does not rise */
      if (Math.abs(dy) >= 1) up = y / dy;
      else up = Math.abs(sx - 1) > 0.001 ? Math.abs(vx - 1) / Math.abs(sx - 1) : 1;
      setStyle(inn, 'transform', `translateY(${y.toFixed(3)}px) scale(${vx.toFixed(5)},${vy.toFixed(5)})`);
      step();
    },
    end: (rest) => {
      if (!rest) return;
      up = 1;
      x = dx;
      y = dy;
      step();
    },
  });
  if (!run) {
    gone();
    return false;
  }
  return true;
}
