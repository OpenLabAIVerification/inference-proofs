/* The layout at every size: the hand-written app (the specification, CARDS_OLD_REF) and the rewrite open side by side
   in the same browser, then both windows are set to each size of a sweep, every 10 px of width from 320 to 2560 px at a
   few heights, and the boxes of what the old code placed from the window (the line under the lit place of the bar and
   under the chapter of the rules, the home's cards, piles and bands, side by side's two forms) must be the same, within a pixel (the old code rounded to whole px; no eye tells 1 px apart in a box's place). (The place of
   the home's pile, which draws nothing of its own, takes the room its row leaves in the rewrite: its card is compared.) The rewrite
   lays these out from its markup and CSS alone, so the size a page is resized to is the size it is first drawn at
   (hydration.spec.ts holds the first frame to the hydrated page). */
import type { Page } from '@playwright/test';
import { expect, serve, test, visit } from './site';

type Box = (string | number)[];
type Surface = {
  name: string;
  address: string;
  heights: readonly number[];
  /* the boxes compared: every element of the selector that is displayed, its kind, place and size */
  boxes: string;
};

const SURFACES: readonly Surface[] = [
  {
    name: 'the bar, Provers lit',
    address: '/',
    heights: [800],
    boxes: '.places-on, .places a',
  },
  { name: 'the bar, Learn lit', address: '/learn', heights: [800], boxes: '.places-on, .places a' },
  { name: 'the bar, Rules lit', address: '/rules', heights: [800], boxes: '.places-on, .places a' },
  {
    name: 'the line under a chapter of the rules',
    address: '/rules/checks',
    heights: [800],
    boxes: '.rules-secs-on, .rules-secs a',
  },
  {
    name: 'the home',
    address: '/',
    heights: [700, 1000],
    boxes: '.provers-table .ipc, .provers-table .provers-none, .provers-band, .provers-model:not(.provers-aside)',
  },
  {
    name: 'the home, a hand open, by proof size',
    address: '/?order=size&open=llama-4-maverick',
    heights: [900],
    boxes: '.provers-table .ipc, .provers-table .provers-none, .provers-band, .provers-model:not(.provers-aside)',
  },
  {
    name: 'the axes, by model size: the plots',
    address: '/axes/size/total',
    heights: [600, 800, 1000, 1200],
    boxes: '.provers-plot, .provers-ch, .provers-off',
  },
  {
    name: 'the axes, on two measures: the plots',
    address: '/axes/verify/fidelity',
    heights: [700, 1000],
    boxes: '.provers-plot, .provers-ch, .provers-off',
  },
  {
    name: 'side by side, two provers',
    address: '/side/flashprove/sash',
    heights: [560, 680, 760, 840, 920, 1000, 1100],
    boxes: '.provers-slot > .ipc, .provers-ledger, .provers-acts, .provers-turn',
  },
  {
    name: 'side by side, one place to fill',
    address: '/side/flashprove',
    heights: [700, 900, 1100],
    boxes: '.provers-slot > .ipc, .provers-choose, .provers-ledger, .provers-acts, .provers-turn',
  },
];

const WIDTHS: number[] = [];
for (let w = 320; w <= 2560; w += 10) WIDTHS.push(w);

/* two lists of boxes alike: the same things, each within a pixel (what no eye tells apart) */
const alike = (a: Box[], b: Box[]): boolean =>
  a.length === b.length &&
  a.every((x, i) => {
    const y = b[i];
    return (
      !!y &&
      x.length === y.length &&
      x.every((v, j) => {
        const u = y[j];
        return typeof v === 'number' && typeof u === 'number' ? Math.abs(v - u) <= 1 : v === u;
      })
    );
  });

/* the boxes of a page, in document order */
function boxes(page: Page, selector: string): Promise<Box[]> {
  return page.evaluate((sel) => {
    const r2 = (x: number): number => Math.round(x * 100) / 100;
    return [...document.querySelectorAll<HTMLElement>(sel)]
      .filter((n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden')
      .map((n) => {
        const b = n.getBoundingClientRect();
        const name = n.dataset['size'] ?? n.dataset['place'] ?? n.className.split(' ')[0] ?? n.tagName;
        return [name, r2(b.left), r2(b.top + scrollY), r2(b.width), r2(b.height), getComputedStyle(n).opacity];
      });
  }, selector);
}

for (const s of SURFACES) {
  test(`the layout at every size: ${s.name}`, async ({ browser }) => {
    test.setTimeout(20 * 60_000);
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const old = await context.newPage();
    const now = await context.newPage();
    const errors = [...(await serve(old, 'old')), ...(await serve(now, 'new'))];
    await visit(old, s.address, 600, 'old');
    await visit(now, s.address, 600, 'new');
    const apart: string[] = [];
    for (const h of s.heights)
      for (const w of WIDTHS) {
        await Promise.all([old.setViewportSize({ width: w, height: h }), now.setViewportSize({ width: w, height: h })]);
        /* the old code lays the page out again in the frame after a resize: its next two frames have been drawn (a
           fixed wait let WebKit picture the old page at the width before) */
        const frames = (): Promise<void> =>
          new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())));
        await Promise.all([old.evaluate(frames), now.evaluate(frames)]);
        const [a, b] = await Promise.all([boxes(old, s.boxes), boxes(now, s.boxes)]);
        if (!alike(a, b)) apart.push(`${w}x${h}: old ${JSON.stringify(a)}\n           new ${JSON.stringify(b)}`);
      }
    await context.close();
    expect(apart.slice(0, 8).join('\n'), `${apart.length} sizes apart`).toBe('');
    expect(errors).toEqual([]);
  });
}
