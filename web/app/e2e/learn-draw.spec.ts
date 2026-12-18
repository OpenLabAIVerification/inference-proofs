/* The drawing of one request, laid out by the style sheet, against the hand-written app that laid it out in script from
   the window: at every 10 px of window width from 320 to 2560, at heights where its forms and its height change, every
   part of the drawing, every token of its texts, its labels, brackets, times and captions and the prover field stand in
   the same boxes, within a pixel (no eye tells 1 px apart in a box's place).

   One choice of words is not compared where it is a tie: the unlit model is named under its outline where its name
   fits the room to the next label, else it is labelled Model. Where the name and the room are within a pixel of each
   other, the two apps may choose apart (an engine sets the name a fraction of a pixel wider or narrower than the
   faces' table the new app reads), and either is right: there the label's words and width are left out, its place
   is still compared.

   The two apps draw a few things with other shapes: the corners around a part are one path in the hand-written app and
   four in the new one, the five lines of an unlit text one path and five rects, an arrow one path and a rect with its
   head, a token a rect and a grid cell with its bar. Each is compared as what is drawn: the corners' and the arrow's
   outer box, each line's pixel row, each bar's box. */
import type { Browser, Page } from '@playwright/test';
import { expect, serve, TARGET, test, url } from './site';

test.skip(TARGET === 'old', 'compares the hand-written app with the new one');

const ADDRESSES = [
  '/learn',
  '/learn/request?prover=flashprove',
  '/learn/proving?prover=flashprove',
  '/learn/proving?prover=sash',
  '/learn/writing?prover=sash',
  '/learn/one-time-work?prover=sash',
  '/learn/model-check?prover=sash',
  '/learn/prompt-check?prover=sash',
  '/learn/reply-check?prover=flashprove',
  '/learn/verify-check?prover=sash',
  '/learn/fidelity-check?prover=sash',
  '/learn/criteria?prover=flashprove',
];
/* two columns at 900 and 1300; one column at 640 (under 650 high); a short window at 540 */
const HEIGHTS = [540, 640, 900, 1300];
/* every 10 px, and the widths where a form changes (761, 1100, 1181) or where a choice was once made apart (653) */
const WIDTHS = [...Array.from({ length: (2560 - 320) / 10 + 1 }, (_, i) => 320 + 10 * i), 653, 759, 761, 1099, 1181];

type Geo = Record<string, string[]> | null;

/* the drawing as boxes relative to its own box, by what they are */
function grab(): Geo {
  const d = document.querySelector<HTMLElement>('.learn-draw');
  if (!d || d.hidden) return null;
  const o = d.getBoundingClientRect();
  const r2 = (r: { x: number; y: number; width: number; height: number }): string =>
    [r.x - o.x, r.y - o.y, r.width, r.height].map((x) => Math.round(x * 100) / 100).join(',');
  type Box = { x: number; y: number; width: number; height: number };
  const union = (rs: Box[]): Box => {
    const x0 = Math.min(...rs.map((r) => r.x));
    const y0 = Math.min(...rs.map((r) => r.y));
    return {
      x: x0,
      y: y0,
      width: Math.max(...rs.map((r) => r.x + r.width)) - x0,
      height: Math.max(...rs.map((r) => r.y + r.height)) - y0,
    };
  };
  /* a shape's geometry (its stroke left out: browsers bound a stroke apart), in the drawing's px: the svg stands at
     the drawing's corner */
  const svg = d.querySelector('svg');
  const shape = (el: Element): Box => {
    if (!(el instanceof SVGGraphicsElement) || !svg) return el.getBoundingClientRect();
    const b = el.getBBox();
    const m =
      svg
        .getCTM()
        ?.inverse()
        .multiply(el.getCTM() ?? new DOMMatrix()) ?? new DOMMatrix();
    const ps = [
      new DOMPoint(b.x, b.y),
      new DOMPoint(b.x + b.width, b.y),
      new DOMPoint(b.x, b.y + b.height),
      new DOMPoint(b.x + b.width, b.y + b.height),
    ].map((q) => q.matrixTransform(m));
    const xs = ps.map((q) => q.x);
    const ys = ps.map((q) => q.y);
    return {
      x: o.x + Math.min(...xs),
      y: o.y + Math.min(...ys),
      width: Math.max(...xs) - Math.min(...xs),
      height: Math.max(...ys) - Math.min(...ys),
    };
  };
  const seen = (el: Element): boolean => {
    for (let e: Element | null = el; e && e !== d; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || Number(cs.opacity) === 0) return false;
    }
    return true;
  };
  const LINES = /^M[\d. ]+H[\d.]+M/;
  const out: Record<string, string[]> = {};
  const add = (k: string, v: string): void => {
    const list = out[k] ?? [];
    list.push(v);
    out[k] = list;
  };
  /* what stands over the drawing keeps 6 px clear of what is above it: the drawing starts lower when a caption asks for
     it. The hand-written app missed it under the cross over the model taken away (its sum met the cross's svg, which
     has no offsetTop, and came out NaN): its drawing is compared as it would have stood, and what is under it with it */
  const margin = Number.parseFloat(getComputedStyle(d).marginTop) || 0;
  /* what is laid out (a list not shown has no box, and no place) */
  const tops = [...d.querySelectorAll('.learn-fx > :not(svg)')]
    .filter((e) => e.getClientRects().length > 0)
    .map((e) => e.getBoundingClientRect().top - o.y);
  const lower = Math.max(0, 6 - Math.min(0, ...tops) - margin);
  add('draw', [o.width, o.height, `${Math.ceil(margin + lower)}px`].join(','));
  for (const g of d.querySelectorAll<SVGGElement>('svg .learn-it')) {
    for (const st of ['learn-on', 'learn-off']) {
      const grp = g.querySelector(`:scope > .${st}`);
      if (!grp) continue;
      const k = `${g.dataset['it']}/${st}`;
      for (const t of grp.querySelectorAll('.learn-tks')) {
        const rs = [...t.querySelectorAll('path')].filter(seen).map(shape);
        if (rs.length) add(k, r2(union(rs)));
      }
      for (const s of grp.querySelectorAll<SVGPathElement>('path.learn-ol')) {
        const dd = s.getAttribute('d') ?? '';
        if (!LINES.test(dd) || !seen(s)) continue;
        for (const m of dd.matchAll(/M([\d.]+) ([\d.]+)H([\d.]+)/g)) {
          const [x0, y, x1] = [Number(m[1]), Number(m[2]), Number(m[3])];
          add(`${g.dataset['it']}/sheet`, r2({ x: o.x + x0, y: o.y + y - 0.5, width: x1 - x0, height: 1 }));
        }
      }
      for (const s of grp.querySelectorAll('rect.learn-shl'))
        if (seen(s)) add(`${g.dataset['it']}/sheet`, r2(shape(s)));
      for (const s of grp.querySelectorAll('rect, path')) {
        if (s.closest('pattern, .learn-tl, .learn-tks') || s.matches('.learn-shl') || !seen(s)) continue;
        if (s.matches('path.learn-ol') && LINES.test(s.getAttribute('d') ?? '')) continue;
        add(k, r2(shape(s)));
      }
    }
  }
  for (const id of ['prompt', 'reply']) {
    for (const r of d.querySelectorAll<SVGRectElement>(`svg .learn-it[data-it=${id}] .learn-on rect`))
      add(`${id}/tok`, [r.x.baseVal.value, r.y.baseVal.value, r.width.baseVal.value, r.height.baseVal.value].join(','));
    for (const t of d.querySelectorAll(`.learn-txt[data-it=${id}] .learn-tok`)) {
      const r = t.getBoundingClientRect();
      const cs = getComputedStyle(t, '::before');
      add(
        `${id}/tok`,
        [r.x - o.x, r.y - o.y, Number.parseFloat(cs.width), Number.parseFloat(cs.height)]
          .map((x) => Math.round(x * 100) / 100)
          .join(','),
      );
    }
  }
  for (const a of d.querySelectorAll<SVGElement>('svg path.learn-ar[data-a], svg .learn-arw')) {
    const parts = a.matches('.learn-arw') ? [...a.children].filter(seen) : [a];
    add(`arrow/${a.dataset['a']}`, `${r2(union(parts.map(shape)))}${a.classList.contains('is-dim') ? ' dim' : ''}`);
  }
  const HTML = [
    '.learn-mname',
    '.learn-mname b',
    '.learn-lab',
    '.learn-lab small',
    '.learn-brk',
    '.learn-brk i',
    '.learn-pf',
    '.learn-pf .fig',
    '.learn-pfl',
    '.learn-pfl p',
    '.learn-altlab',
    '.learn-alt',
    '.learn-alt u',
    '.learn-altln',
    '.learn-verdict',
    '.learn-strike',
  ];
  for (const sel of HTML)
    for (const e of d.querySelectorAll(sel)) {
      if (!seen(e) || !e.getClientRects().length) continue;
      const cs = getComputedStyle(e);
      /* a label as a reader sees it: the words of its parts shown, and whether it is seen */
      const shown = [...e.children].filter((x) => x.tagName === 'SPAN' && getComputedStyle(x).display !== 'none');
      const words = shown.map((x) => (x.textContent ?? '').toUpperCase()).join(' ');
      let what = '';
      if (sel === '.learn-mname b') what = cs.fontSize;
      else if (sel === '.learn-lab') what = `${e.getAttribute('data-it')}|${words}|${cs.visibility}`;
      add(sel, `${r2(e.getBoundingClientRect())} ${what}`);
    }
  for (const e of document.querySelectorAll('.learn-pick')) {
    if (!e.getClientRects().length) continue;
    const r = e.getBoundingClientRect();
    add('pick', [r.x, r.y + scrollY + (r.y > o.bottom ? lower : 0), r.width, r.height].join(','));
  }
  return out;
}

/* the new app's choice of the unlit model's words is a tie where the name's width (--dw-Ln) is within a pixel of the
   room to the next label (learn.css, --dw-nm) */
function tie(): boolean {
  const d = document.querySelector<HTMLElement>('.learn-draw');
  if (!d) return false;
  const cs = getComputedStyle(d);
  const v = (n: string): number => Number.parseFloat(cs.getPropertyValue(n)) || 0;
  const room = v('--dw-rx') + v('--dw-two') * (v('--dw-fx') - v('--dw-rx')) - v('--dw-mx') - 6;
  return Math.abs(v('--dw-Ln') - room) <= 1;
}

/* in a tie, the model's label is compared by its place alone: its words and its width are left out */
function untie(g: Geo): Geo {
  if (g === null) return g;
  const labs = (g['.learn-lab'] ?? []).map((v) => {
    const { nums, tag } = entry(v);
    if (!tag.startsWith('model|')) return v;
    const [x = 0, y = 0, , h = 0] = nums;
    return `${[x, y, 0, h].join(',')} model|*|${tag.split('|')[2] ?? ''}`;
  });
  return { ...g, '.learn-lab': labs };
}

/* two drawings alike: the same parts, each box within a pixel, in an order that does not depend on fractions (a token
   keeps its place in the text; anything else is sorted by its place) */
const PX = 1;
/* a token of a text, and the mark on it, stands on its column of the text's grid: the columns are a unit of the line
   each, where the hand-written app rounded each column's start to a whole pixel: a token is compared in reading order,
   its box within 2 px */
const PX_TOKEN = 2;
const near = (k: string): number => (k.endsWith('/tok') || k.startsWith('.learn-alt') ? PX_TOKEN : PX);
type Entry = { nums: number[]; tag: string };
const entry = (v: string): Entry => {
  const [box = '', ...rest] = v.split(' ');
  return { nums: box.split(',').map((x) => Number.parseFloat(x)), tag: rest.join(' ') };
};
const byPlace = (a: Entry, b: Entry): number => {
  for (let i = 0; i < Math.min(a.nums.length, b.nums.length); i++) {
    const d = (a.nums[i] ?? 0) - (b.nums[i] ?? 0);
    if (Math.abs(d) > PX) return d;
  }
  return a.tag.localeCompare(b.tag);
};
function apart(a: Geo, b: Geo): string[] {
  if (a === null || b === null) return a === b ? [] : [`drawn: ${a !== null} against ${b !== null}`];
  const out: string[] = [];
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const order = (v: string[] | undefined): Entry[] => {
      const es = (v ?? []).map(entry);
      return k.endsWith('/tok') ? es : es.sort(byPlace);
    };
    const x = order(a[k]);
    const y = order(b[k]);
    if (x.length !== y.length) {
      out.push(`${k}: ${x.length} against ${y.length}`);
      continue;
    }
    x.forEach((e, i) => {
      const f = y[i];
      const same =
        !!f &&
        e.tag === f.tag &&
        e.nums.length === f.nums.length &&
        e.nums.every((n, j) => Math.abs(n - (f.nums[j] ?? Number.NaN)) <= near(k));
      const say = (z: Entry | undefined): string => (z ? `${z.nums.join(',')} ${z.tag}`.trim() : 'none');
      if (!same) out.push(`${k}: ${say(e)} against ${say(f)}`);
    });
  }
  return out;
}

async function open(browser: Browser, target: 'old' | 'new', address: string, height: number): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: WIDTHS[0] ?? 320, height }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await serve(page, target);
  await page.goto(url(address, target), { waitUntil: 'load' });
  await page.waitForFunction(() => document.fonts.status === 'loaded' && !!document.querySelector('.learn-draw'));
  await page.waitForTimeout(600);
  return page;
}

for (const address of ADDRESSES)
  for (const height of HEIGHTS)
    test(`${address} at ${height} px high: the drawing as the hand-written app drew it`, async ({ browser }) => {
      test.setTimeout(900_000);
      const old = await open(browser, 'old', address, height);
      const now = await open(browser, 'new', address, height);
      for (const width of WIDTHS) {
        await old.setViewportSize({ width, height });
        await now.setViewportSize({ width, height });
        /* the hand-written app lays the drawing out again on the next frame of a resize */
        await old.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        await now.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        const tied = await now.evaluate(tie);
        const a = await now.evaluate(grab);
        const b = await old.evaluate(grab);
        expect.soft(apart(tied ? untie(a) : a, tied ? untie(b) : b), `${address} at ${width} by ${height}`).toEqual([]);
      }
      await old.context().close();
      await now.context().close();
    });
