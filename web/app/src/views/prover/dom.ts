/* The prover page's measurement hooks and helpers (with pointing.ts, the only modules of the page that read the DOM):
   where the reader is (the section read, the rail stuck), which sections have come into view, the height of the
   buttons under the card, the line under the current tab, the place a section or an item lands at, the focus a
   followed tab gives. Components take what these hooks return and render it; they never query or write the DOM. */
import { type RefObject, useCallback, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from 'react';
import { useLayout } from '../../app/layout';
import { land, scrollTo } from '../../app/motion';
import { frame, useFrame } from '../../app/store';
import { fonts, fontsIn } from '../../lib/fonts';
import { reduced } from '../../lib/media';
import { nextFrame, useNextFrame } from '../../lib/time';
import { isSection, SECTIONS, type Section } from './def';
import type { Target } from './state';

type El = RefObject<HTMLElement | null>;
const px = (v: string): number => Number.parseFloat(v) || 0;

/* ---------------- the lines the page reads at ----------------
   top: where the rail sticks (under the bar); line: the reading line, under the stuck rail (and the name strip that
   rides over it under 1180 px), 28 px down; h: the window's height. Measured once drawn and after each layout pass (a
   resize, the faces landing). */
export type Lines = { top: number; line: number; h: number };
function linesOf(root: HTMLElement, rail: HTMLElement): Lines {
  const top = px(getComputedStyle(rail).top);
  const strip = px(getComputedStyle(root).getPropertyValue('--prover-id-h'));
  return { top, line: top + rail.offsetHeight + strip + 28, h: innerHeight };
}
export function useLines(root: El, rail: El): Lines | null {
  const [l, setL] = useState<Lines | null>(null);
  const measure = useCallback((): void => {
    const r = root.current;
    const rl = rail.current;
    if (!r || !rl) return;
    const n = linesOf(r, rl);
    setL((was) => (was && was.top === n.top && was.line === n.line && was.h === n.h ? was : n));
  }, [root, rail]);
  useLayoutEffect(measure, [measure]);
  useLayout(measure);
  return l;
}
const sectionsOf = (sheet: HTMLElement): HTMLElement[] => [...sheet.querySelectorAll<HTMLElement>('.prover-sec')];
export const secOf = (n: Element): Section | null => {
  const k = n.getAttribute('data-sec');
  return isSection(k) ? k : null;
};

/* ---------------- the section read ----------------
   The last section whose top has passed the reading line, or the last section once the page is scrolled to its end;
   null above the first. Each section is watched against the window above the line (its top passes the line in either
   direction, however far the page jumps), the page's end against the window under its foot. onRead hears each change:
   by the reader (scrolled), or not (the first reading, a reading taken again at other lines). `undefined` until the
   first reading. Watched again for each prover and at each new measure of the lines. */
export function useReading(
  sheet: El,
  ln: Lines | null,
  id: string,
  onRead: (now: Section | null, byReader: boolean) => void,
): Section | null | undefined {
  const [read, setRead] = useState<{ id: string; now: Section | null } | null>(null);
  const heard = useEffectEvent(onRead);
  useEffect(() => {
    const sh = sheet.current;
    if (!sh || !ln || typeof IntersectionObserver === 'undefined') return;
    let above: ReadonlySet<Section> | null = null;
    let atEnd: boolean | null = null;
    let last: Section | null | undefined;
    const settle = (): void => {
      if (!above || atEnd == null) return;
      const now = readOf(above, atEnd);
      if (now === last) return;
      heard(now, last !== undefined);
      last = now;
      setRead({ id, now });
    };
    const secs = new IntersectionObserver(
      (es) => {
        const next = new Set(above ?? []);
        for (const e of es) {
          const k = secOf(e.target);
          if (k && e.isIntersecting) next.add(k);
          else if (k) next.delete(k);
        }
        above = next;
        settle();
      },
      { rootMargin: `100000px 0px ${ln.line - ln.h}px 0px` },
    );
    const foot = new IntersectionObserver(
      ([e]) => {
        atEnd = !!e && !e.isIntersecting;
        settle();
      },
      { rootMargin: `${-(ln.h + 2)}px 0px 100000px 0px` },
    );
    for (const n of sectionsOf(sh)) secs.observe(n);
    foot.observe(document.body);
    return () => {
      secs.disconnect();
      foot.disconnect();
    };
  }, [sheet, ln, id]);
  return read && read.id === id ? read.now : undefined;
}
function readOf(set: ReadonlySet<Section>, end: boolean): Section | null {
  const last = [...SECTIONS].reverse().find(([k]) => set.has(k))?.[0] ?? null;
  return last && end ? 'runs' : last;
}

/* ---------------- the rail stuck ----------------
   The rail sticks under the bar once the head above it has gone under the rail's line. A change the reader makes
   moves the name strip in (under 1180 px); the first reading, one made while the screen is put back, and one after a
   jump the page made (settle) are drawn in one frame (quiet: prover.css .is-flat holds every move for two frames). */
export type Stuck = { stuck: boolean; quiet: boolean; settle: () => void };
export function useStuck(head: El, rail: El, ln: Lines | null, id: string): Stuck {
  const [st, setSt] = useState({ id, stuck: false, quiet: false });
  const later = useNextFrame();
  const apply = useCallback(
    (at: string, stuck: boolean, quiet: boolean): void => {
      setSt((was) => (was.id === at && was.stuck === stuck ? was : { id: at, stuck, quiet }));
      if (quiet) later.start(() => later.start(() => setSt((was) => (was.quiet ? { ...was, quiet: false } : was))));
    },
    [later],
  );
  useEffect(() => {
    const h = head.current;
    if (!h || !ln || typeof IntersectionObserver === 'undefined') return;
    let first = true;
    const io = new IntersectionObserver(
      ([e]) => {
        if (!e) return;
        apply(id, !e.isIntersecting && e.boundingClientRect.bottom <= ln.top + 1, first || frame().still);
        first = false;
      },
      { rootMargin: `${-(ln.top + 1)}px 0px 0px 0px` },
    );
    io.observe(h);
    return () => io.disconnect();
  }, [head, ln, id, apply]);
  const settle = (): void => {
    const rl = rail.current;
    if (rl && ln) apply(id, rl.getBoundingClientRect().top <= ln.top + 1, true);
  };
  const mine = st.id === id;
  return { stuck: mine && st.stuck, quiet: mine && st.quiet, settle };
}

/* ---------------- the sections come into view ----------------
   A section's drawings draw themselves when it comes into view (prover.css .is-in); a page put back as it was (Back, a
   reload) or read with reduced motion is drawn whole. `see` brings a section in at once (the page travels to it). */
export type Seen = { seen: ReadonlySet<Section>; whole: boolean; see: (k: Section) => void };
const ALL: ReadonlySet<Section> = new Set(SECTIONS.map(([k]) => k));
export function useSeen(sheet: El, id: string): Seen {
  const [st, setSt] = useState<{ id: string; whole: boolean; seen: ReadonlySet<Section> }>({
    id,
    whole: false,
    seen: new Set(),
  });
  useEffect(() => {
    const sh = sheet.current;
    if (!sh) return;
    if (typeof IntersectionObserver === 'undefined' || reduced() || frame().still) {
      setSt({ id, whole: true, seen: ALL });
      return;
    }
    setSt((was) => (was.id === id ? was : { id, whole: false, seen: new Set() }));
    const io = new IntersectionObserver(
      (es) => {
        const inn = es.filter((e) => e.isIntersecting).map((e) => e.target);
        for (const n of inn) io.unobserve(n);
        const ks = inn.map(secOf).filter((k): k is Section => k != null);
        if (ks.length) setSt((was) => (was.id === id ? { ...was, seen: new Set([...was.seen, ...ks]) } : was));
      },
      { rootMargin: '0px 0px -12% 0px' },
    );
    for (const n of sectionsOf(sh)) io.observe(n);
    return () => io.disconnect();
  }, [sheet, id]);
  const mine = st.id === id;
  return {
    seen: mine ? st.seen : new Set(),
    whole: mine && st.whole,
    see: (k) => setSt((was) => (was.seen.has(k) ? was : { ...was, seen: new Set([...was.seen, k]) })),
  };
}

/* ---------------- the buttons under the card ----------------
   Their height (one row or two), which the held column's place under the rail takes into account (prover.css). */
export function useHeight(el: El): number | null {
  const [h, setH] = useState<number | null>(null);
  useLayoutEffect(() => {
    const n = el.current;
    if (!n || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => setH(n.offsetHeight));
    ro.observe(n);
    return () => ro.disconnect();
  }, [el]);
  return h;
}

/* ---------------- the line under the current tab ----------------
   The line is placed by the browser under the tab it marks (prover.css, anchor positioning). When the tab changes it
   glides there from the tab it was under, on the motion engine, unless the change is a jump or the screen is put back;
   a row of tabs wider than a narrow window scrolls the current tab into it. */
export function useTabLine(tabs: El, line: El, at: Section | null, move: 'glide' | 'jump'): void {
  const was = useRef<Section | null>(at);
  useLayoutEffect(() => {
    const before = was.current;
    was.current = at;
    const row = tabs.current;
    const l = line.current;
    if (!row || before === at) return;
    const tab = at ? row.querySelector<HTMLElement>(`[data-tab="${at}"]`) : null;
    const from = before ? row.querySelector<HTMLElement>(`[data-tab="${before}"]`) : null;
    if (l && tab && from && move === 'glide' && !frame().still) {
      const r = l.getBoundingClientRect();
      const f = from.getBoundingClientRect();
      land(new Map([[l, new DOMRect(f.left, r.top, f.width, r.height)]]));
    }
    if (tab && row.scrollWidth > row.clientWidth + 1) {
      const x = Math.max(
        0,
        Math.min(tab.offsetLeft - (row.clientWidth - tab.offsetWidth) / 2, row.scrollWidth - row.clientWidth),
      );
      row.scrollTo({ left: x, behavior: move === 'jump' || reduced() ? 'auto' : 'smooth' });
    }
  }, [tabs, line, at, move]);
}

/* ---------------- places ---------------- */
/* the y a place lands at: a section with its own air under the rail and nothing of the section before it in sight; a
   criterion 20 px under the rail; the page's top for no place */
export function landing(root: HTMLElement, sheet: HTMLElement, rail: HTMLElement, t: Target): number {
  const sec = t.section ? sheet.querySelector<HTMLElement>(`.prover-sec[data-sec="${t.section}"]`) : null;
  const item = t.item ? sheet.querySelector(`.prover-cr[data-crit="${t.item}"]`) : null;
  const n = item ?? sec;
  if (!n) return 0;
  const { line } = linesOf(root, rail);
  return Math.max(0, n.getBoundingClientRect().top + scrollY - (line - 28) - (n === sec ? -1 : 20));
}
/* the page is at its top: nothing has scrolled it (a place the page lands on is only taken from the top) */
export const atTop = (): boolean => scrollY < 4;
/* a tab followed gives the focus to its section's name, without moving the page */
export function focusHeading(k: Section | null): void {
  if (k) document.getElementById(`prover-h-${k}`)?.focus({ preventScroll: true });
}
/* once the faces are in (a place is measured with them), at the next frame: fn runs then, unless cancelled first */
export function whenFacesIn(fn: () => void): () => void {
  let gone = false;
  const t = nextFrame();
  t.start(() => {
    if (fontsIn()) fn();
    else
      void fonts().then(() => {
        if (!gone) t.start(fn);
      });
  });
  return () => {
    gone = true;
    t.cancel();
  };
}

/* ---------------- the deep dive ----------------
   The part its address names is brought under the bar once the faces are in, unless the frame puts the reader back; the
   part read is the last one whose top has passed the upper third of the window. */
export function usePart(sheet: El, id: string, part: string | null): string | null {
  const [read, setRead] = useState<string | null>(null);
  const same = useFrame((x) => x.same);
  /* biome-ignore lint/correctness/useExhaustiveDependencies: a link to the part shown (same) brings it back in sight */
  useLayoutEffect(() => {
    if (frame().how.y != null || !part) return;
    return whenFacesIn(() => {
      const n = sheet.current?.querySelector(`[data-deep="${part}"]`);
      if (n) scrollTo(n, !atTop());
    });
  }, [sheet, id, part, same]);
  /* biome-ignore lint/correctness/useExhaustiveDependencies: another prover's parts are other elements */
  useEffect(() => {
    const sh = sheet.current;
    if (!sh || typeof IntersectionObserver === 'undefined') return;
    const list = [...sh.querySelectorAll<HTMLElement>('[data-deep]')];
    const above = new Set<Element>();
    const io = new IntersectionObserver(
      (es) => {
        for (const e of es)
          if (e.isIntersecting) above.add(e.target);
          else above.delete(e.target);
        setRead(list.findLast((n) => above.has(n))?.dataset['deep'] ?? null);
      },
      { rootMargin: '100000px 0px -66% 0px' },
    );
    for (const n of list) io.observe(n);
    return () => io.disconnect();
  }, [sheet, id]);
  return read;
}
