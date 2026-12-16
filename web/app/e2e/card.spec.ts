/* The card as the old one looked: every kind, size and side of the real data, drawn by the old card (js/card.js at
   OLD_REF, Card.create in the old app) and by the new one (src/card, in the lab: drawn as the server draws it, then
   hydrated), in the same place on the same ground; the old one's picture is the reference, and the new one is held to
   it with the suite's perceptual tolerance (playwright.config.ts). Then a turn (its ends compared the same way, its
   course held to the contract of a move), a mark, the parts shown, another record, another size, and the part under
   the pointer, compared the same way.

   Build the lab first:   npx vite build --config app/lab.config.ts
   Then:                  npx playwright test --config app/playwright.config.ts card.spec.ts
   The pictures of the old card are written where the gate reads its references (e2e/.refs/<browser>/card-*),
   anew on every run. */
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { expect, type Page, test } from '@playwright/test';
import { looksAsReference } from './looks';
import { oldTree, WEB } from './site';

const ORIGIN = 'http://card.test';
const LAB = path.join(WEB, 'app', 'e2e', '.lab');
const TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css',
  '.js': 'text/javascript',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
  '.png': 'image/png',
};

/* /app/ and /og/ come from the old app; /lab/ serves the lab and /lab/data/ its data. Fonts and publisher marks
   come from the new app's public files. */
function fileOf(p: string): string | null {
  const old = oldTree();
  let f: string | null = null;
  if (p.startsWith('/fonts/') || p.startsWith('/members/') || p.startsWith('/publishers/'))
    f = path.join(WEB, 'app', 'public', p);
  else if (p.startsWith('/og/')) f = path.join(old, p);
  else if (p.startsWith('/app/')) f = path.join(old, p);
  else if (p.startsWith('/lab/data/')) f = path.join(WEB, 'app', 'data', p.slice('/lab/data/'.length));
  else if (p.startsWith('/lab/')) f = path.join(LAB, p.slice('/lab/'.length));
  return f && existsSync(f) && statSync(f).isFile() ? f : null;
}
async function serve(page: Page): Promise<string[]> {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(`page error: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console error: ${m.text().slice(0, 300)}`);
  });
  await page.route(`${ORIGIN}/**`, (route) => {
    const p = decodeURIComponent(new URL(route.request().url()).pathname);
    const f = fileOf(p);
    if (!f) {
      if (!p.endsWith('favicon.ico')) errors.push(`404 ${p}`);
      return route.fulfill({ status: 404, body: 'not found' });
    }
    return route.fulfill({
      status: 200,
      contentType: TYPES[path.extname(f)] ?? 'application/octet-stream',
      body: readFileSync(f),
    });
  });
  return errors;
}

/* the old app's globals, as far as this file reads them */
type OldCard = {
  create(kind: string, data: unknown, opts: { size: string; side: string }): HTMLElement;
  flip(el: HTMLElement, side?: string): HTMLElement;
  fonts: Promise<unknown>;
};
type OldIP = { rungs: { id: string; systems: { id: string }[] }[]; not_run: { id: string }[] };
declare global {
  interface Window {
    Card?: OldCard;
    IP?: OldIP;
    /* the parts the old card told, in the pointer test */
    told?: (string | null)[];
  }
}

type Spec = {
  kind: 'prover' | 'model' | 'notrun' | 'pile';
  id: string;
  size: 'hand' | 'table' | 'mini' | 'plate';
  side: 'front' | 'back';
  w?: number;
};

/* a fixed host on the night ground, the same in both pages; the card is drawn in it */
const HOST = { left: 24, top: 24, pad: 16 };
async function host(page: Page): Promise<void> {
  await page.evaluate((h) => {
    document.getElementById('host')?.remove();
    document.getElementById('ground')?.remove();
    /* nothing else of the page is drawn: the card is alone on both pages */
    for (const c of document.body.children) if (c instanceof HTMLElement) c.style.display = 'none';
    /* the night ground under the host: the host's last row of pixels, cut by a card whose height is not a whole number
       of px, falls on it in both pages */
    const ground = document.createElement('div');
    ground.id = 'ground';
    Object.assign(ground.style, { position: 'fixed', inset: '0', background: '#07080c', zIndex: '999' });
    document.body.append(ground);
    const el = document.createElement('div');
    el.id = 'host';
    Object.assign(el.style, {
      position: 'fixed',
      left: `${h.left}px`,
      top: `${h.top}px`,
      padding: `${h.pad}px`,
      background: '#07080c',
      zIndex: '1000',
    });
    document.body.append(el);
  }, HOST);
}

/* `ip`: other data than the data's own, given to both apps in place of their file */
async function openOld(page: Page, ip?: unknown): Promise<string[]> {
  const errors = await serve(page);
  if (ip !== undefined)
    await page.route(`${ORIGIN}/app/data/ip.js`, (r) =>
      r.fulfill({ contentType: 'text/javascript', body: `window.IP = ${JSON.stringify(ip)};` }),
    );
  await page.goto(`${ORIGIN}/app/index.html#/about`, { waitUntil: 'load' });
  await page.waitForFunction(() => !!window.Card && !!window.IP);
  await page.evaluate(async () => {
    await window.Card?.fonts;
    await document.fonts.ready;
  });
  await page.waitForTimeout(400);
  await host(page);
  await page.mouse.move(1199, 899);
  return errors;
}
async function openNew(page: Page, ip?: unknown): Promise<string[]> {
  const errors = await serve(page);
  if (ip !== undefined)
    await page.route(`${ORIGIN}/lab/data/ip.json`, (r) =>
      r.fulfill({ contentType: 'application/json', body: JSON.stringify(ip) }),
    );
  await page.goto(`${ORIGIN}/lab/index.html`, { waitUntil: 'load' });
  await page.waitForFunction(() => !!window.lab);
  await host(page);
  await page.mouse.move(1199, 899);
  return errors;
}

async function drawOld(page: Page, s: Spec): Promise<void> {
  await page.evaluate((s) => {
    const C = window.Card;
    const IP = window.IP;
    const h = document.getElementById('host');
    if (!C || !IP || !h) throw new Error('the old app is not drawn');
    const records = {
      prover: () => IP.rungs.flatMap((r) => r.systems).find((x) => x.id === s.id),
      model: () => IP.rungs.find((r) => r.id === s.id),
      notrun: () => IP.not_run.find((n) => n.id === s.id),
      pile: () => ({ count: IP.not_run.length, label: 'systems not run' }),
    };
    const data = records[s.kind]();
    if (!data) throw new Error(`no ${s.kind} ${s.id}`);
    h.replaceChildren();
    if (s.w) h.style.setProperty('--card-w', `${s.w}px`);
    else h.style.removeProperty('--card-w');
    h.append(C.create(s.kind, data, { size: s.size, side: s.side }));
  }, s);
  await page.evaluate(() => document.fonts.ready);
}
async function drawNew(page: Page, s: Spec): Promise<{ styles: number; errors: string[] }> {
  const r = await page.evaluate(async (s) => {
    const h = document.getElementById('host');
    if (!window.lab || !h) throw new Error('the lab is not drawn');
    return window.lab.render(h, s);
  }, s);
  await page.evaluate(() => document.fonts.ready);
  return r;
}

/* the old card's picture once it is stable (the gate, on the new side, waits for two equal pictures too) */
async function stable(page: Page, animations: 'disabled' | 'allow'): Promise<Buffer> {
  let last: Buffer | null = null;
  for (let i = 0; i < 6; i++) {
    const png = await page.locator('#host').screenshot({ animations, caret: 'hide', scale: 'css' });
    if (last && png.equals(last)) return png;
    last = png;
  }
  if (!last) throw new Error('no picture');
  return last;
}

/* the reference: the old card's picture, written where the gate reads it */
function reference(name: string, png: Buffer): void {
  const file = test.info().snapshotPath(name, { kind: 'screenshot' });
  mkdirSync(path.dirname(file), { recursive: true });
  writeFileSync(file, png);
}

const CARDS: { kind: Spec['kind']; id: string }[] = [
  { kind: 'prover', id: 'flashprove' },
  { kind: 'prover', id: 'sash' },
  { kind: 'model', id: 'llama-4-maverick' },
  { kind: 'model', id: 'gpt-2' },
  { kind: 'notrun', id: 'attestable' },
  { kind: 'pile', id: 'not-run' },
];
/* the four sizes, and widths a view sets (--card-w): the narrowest card on the table, a card in hand on a narrow
   window, a small card with little room */
const SIZES: { size: Spec['size']; w?: number }[] = [
  { size: 'hand' },
  { size: 'hand', w: 420 },
  { size: 'table' },
  { size: 'table', w: 256 },
  { size: 'mini' },
  { size: 'mini', w: 150 },
  { size: 'plate' },
];
const SIDES: Spec['side'][] = ['front', 'back'];
/* faces drawn anew on purpose, so no longer held to the old card's picture: the unprinted side of a card (a system not
   run, the top card of a pile) is the back of a playing card since 2026-12-02, at the full sizes (a small card is as
   it was); a prover's two sides print fewer words since 2026-12-10 (no standing on a passed front, no head or question
   over the criteria, the model without "on", the place "of 3"), at the full sizes (RFC-0018 Q57) */
const redrawn = (s: Pick<Spec, 'kind' | 'side' | 'size'>): boolean =>
  (s.kind === 'pile' || s.kind === 'prover' || (s.kind === 'notrun' && s.side === 'front')) &&
  (s.size === 'hand' || s.size === 'table');

test.use({ viewport: { width: 1200, height: 900 }, deviceScaleFactor: 1 });
test.describe.configure({ mode: 'parallel' });

test.beforeAll(() => {
  oldTree();
  if (!existsSync(path.join(LAB, 'index.html')))
    throw new Error('build the lab first: npx vite build --config app/lab.config.ts');
});

for (const c of CARDS)
  for (const z of SIZES)
    for (const side of SIDES) {
      if ((c.kind === 'pile' || z.size === 'mini' || z.size === 'plate') && side === 'back') continue;
      const name = `card-${c.kind}-${c.id}-${z.size}${z.w ? `-${z.w}` : ''}-${side}.png`;
      test(`${c.kind} ${c.id}, ${z.size}${z.w ? ` at ${z.w} px` : ''}, ${side}`, async ({ browser }) => {
        const spec: Spec = { ...c, ...z, side };
        const a = await browser.newPage();
        const b = await browser.newPage();
        const [oldErrors, newErrors] = await Promise.all([openOld(a), openNew(b)]);
        await drawOld(a, spec);
        const drawn = await drawNew(b, spec);
        /* the server's markup carries no style attribute, and hydrates as drawn */
        expect(drawn.styles).toBe(0);
        expect(drawn.errors).toEqual([]);
        expect(await b.locator('#host [style]').count()).toBe(0);
        if (!redrawn(spec)) {
          reference(name, await stable(a, 'disabled'));
          await looksAsReference(b.locator('#host'), name, { animations: 'disabled' });
        }
        expect(oldErrors).toEqual([]);
        expect(newErrors).toEqual([]);
        await Promise.all([a.close(), b.close()]);
      });
    }

test('publisher marks load on the full prover cards', async ({ browser }) => {
  const page = await browser.newPage();
  const errors = await openNew(page);
  for (const [id, mark, description] of [
    ['flashprove', 'Anthropic', /Published by Anthropic\./],
    ['sash', 'SASH', /Published by SASH\./],
    ['zkvm-inference', 'GitHub', /Published by \S+ on GitHub\./],
  ] as const) {
    await drawNew(page, { kind: 'prover', id, size: 'table', side: 'front', w: 256 });
    const host = page.locator('#host');
    const image = host.getByAltText(mark, { exact: true });
    await image.evaluate((img: HTMLImageElement) => img.decode());
    await expect(image).toBeVisible();
    await expect(host.getByRole('button')).toHaveAccessibleDescription(description);
  }
  expect(errors).toEqual([]);
  await page.close();
});

test('the model and cost label fit the band on both faces at the narrowest table width', async ({ browser }) => {
  const page = await browser.newPage();
  const errors = await openNew(page);
  for (const id of ['flashprove', 'sash', 'zkvm-inference'])
    for (const side of SIDES) {
      await drawNew(page, { kind: 'prover', id, size: 'table', side, w: 256 });
      const field = page.locator(`#host .ipc-${side} .ipc-field`);
      const title = field.locator('.ipc-field-title');
      await expect(title.locator('[data-part="model"]')).toBeVisible();
      const overflow = await title.evaluate((el) => el.scrollWidth - el.clientWidth);
      expect(overflow, `${id} ${side}`).toBeLessThanOrEqual(1);
    }
  expect(errors).toEqual([]);
  await page.close();
});

/* A figure missing from a row (no board holds one today, and the old card printed no cause): the new card alone, at
   every size, on the data with FlashProve's proof size and one-time work missing for a reason. "Not measured" stays in
   its column and every word of the row clear of the next column; the cause stands under the row on one line, inside the print; the
   list under it keeps every row's words inside the row; the imprint stays on the sheet. A small card prints no row.
   Its pictures are written to the run's output (e2e/.out), to be looked at. */
const CAUSE = 'a number it is calculated from is missing';
const NONE = { v: null, unit: 'B', n: null, min: null, max: null, reason: 'missing_input', why: CAUSE };
function missingOn(x: unknown): unknown {
  if (Array.isArray(x)) return x.map(missingOn);
  if (!x || typeof x !== 'object') return x;
  const o = Object.fromEntries(Object.entries(x).map(([k, v]) => [k, missingOn(v)]));
  if (o['id'] !== 'flashprove') return o;
  const once = o['once'];
  return { ...o, proof_bytes: NONE, once: once && typeof once === 'object' ? { ...once, seconds: NONE } : once };
}
type RowLook = { cause: { text: string; lines: number; spill: number } | null; cells: number; out: string[] };
for (const z of SIZES)
  for (const side of SIDES) {
    if ((z.size === 'mini' || z.size === 'plate') && side === 'back') continue;
    const at = `${z.size}${z.w ? `-${z.w}` : ''}-${side}`;
    test(`a figure missing from a row: prover flashprove, ${at}`, async ({ browser }, info) => {
      const b = await browser.newPage();
      const errors = await openNew(b, missingOn(ownIp()));
      const drawn = await drawNew(b, { kind: 'prover', id: 'flashprove', ...z, side });
      expect(drawn.styles).toBe(0);
      expect(drawn.errors).toEqual([]);
      const look = await b.evaluate((side): RowLook => {
        const face = document.querySelector(`#host .ipc-${side === 'back' ? 'back' : 'front'}`);
        if (!face) return { cause: null, cells: 0, out: ['no face'] };
        const out: string[] = [];
        /* where an element prints: across, its words as laid out; down, its own box (a line of the card is a box of
           line-height .8 that hugs its capitals) */
        const ink = (el: Element): DOMRect => {
          const r = document.createRange();
          r.selectNodeContents(el);
          const w = r.getBoundingClientRect();
          const e = el.getBoundingClientRect();
          return new DOMRect(w.left, e.top, w.width, e.height);
        };
        const inside = (what: string, a: DOMRect, b: DOMRect): void => {
          if (a.width === 0) return;
          if (a.left < b.left - 0.5 || a.right > b.right + 0.5 || a.top < b.top - 0.5 || a.bottom > b.bottom + 0.5)
            out.push(
              `${what}: ${a.left.toFixed(1)}-${a.right.toFixed(1)} x ${a.top.toFixed(1)}-${a.bottom.toFixed(1)}`,
            );
        };
        /* a cell's words end before the next cell's rule; the last cell's may run into the print's margin (as "Same
           tokens" does at 256 px on any board), never off the sheet */
        const cells = [...face.querySelectorAll('.ipc-figs > .ipc-fig')];
        cells.forEach((c, i) => {
          const box = c.getBoundingClientRect();
          const next = cells[i + 1]?.getBoundingClientRect().left ?? face.getBoundingClientRect().right;
          const room = new DOMRect(box.left, box.top, next - box.left, box.height);
          for (const t of c.children) inside(`words of ${c.getAttribute('data-part')}`, ink(t), room);
        });
        for (const r of face.querySelectorAll('.ipc-cr'))
          for (const t of r.querySelectorAll('.ipc-cn, .ipc-ask, .ipc-det, .ipc-gr'))
            if (getComputedStyle(t).display !== 'none') inside('a row of the list', ink(t), r.getBoundingClientRect());
        const sheet = face.getBoundingClientRect();
        const foot = face.querySelector('.ipc-foot');
        if (foot) inside('the imprint', foot.getBoundingClientRect(), sheet);
        const c = face.querySelector('.ipc-cause');
        const figs = face.querySelector('.ipc-figs');
        if (!c || !figs) return { cause: null, cells: cells.length, out };
        const r = document.createRange();
        r.selectNodeContents(c);
        const lines = new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size;
        const spill = Math.max(0, r.getBoundingClientRect().right - figs.getBoundingClientRect().right);
        return {
          cause: { text: c.textContent, lines, spill },
          cells: cells.length,
          out,
        };
      }, side);
      await b.evaluate(() => document.fonts.ready);
      await b.locator('#host').screenshot({ path: info.outputPath(`missing-${at}.png`) });
      if (z.size === 'mini' || z.size === 'plate') expect(look).toEqual({ cause: null, cells: 0, out: [] });
      else {
        expect(look.cause).toEqual({ text: CAUSE, lines: 1, spill: 0 });
        expect(look.out).toEqual([]);
      }
      expect(errors).toEqual([]);
      await b.close();
    });
  }

/* the turn. Its ends look as the old card's; its course is a spring of the new app's engine (the owner let
   the time of a move change), held to the contract of every move: at rest within 500 ms, transform and opacity only,
   no jump when it starts, sent back from where it is with no jump, quiet under reduced motion */
type Frame = { t: number; angle: number | null; turning: boolean; props: string[] };
/* the card turned to a side by the lab, then sampled at every frame until it is at rest: the angle the card is drawn
   at, its flag, and every property written in a style attribute of the card; `reverseAt` sends it back after the
   card has turned at least that many degrees. */
async function film(page: Page, to: 'back' | 'front', reverseAt?: number): Promise<{ frames: Frame[]; sent: number }> {
  return page.evaluate(
    ({ to, reverseAt }) =>
      new Promise<{ frames: Frame[]; sent: number }>((done) => {
        const el = document.querySelector<HTMLElement>('#host .ipc');
        const turn = el?.querySelector<HTMLElement>('.ipc-turn');
        if (!el || !turn || !window.lab) throw new Error('no card');
        const lab = window.lab;
        const frames: Frame[] = [];
        const angle = (): number | null => {
          const m = /rotateY\((-?[\d.]+)deg\)/.exec(turn.style.transform);
          return m ? Number(m[1]) : null;
        };
        const sample = (t: number): void => {
          const props = new Set<string>();
          for (const n of [el, ...el.querySelectorAll<HTMLElement>('[style]')])
            for (let i = 0; i < n.style.length; i++) props.add(n.style.item(i));
          frames.push({ t, angle: angle(), turning: el.classList.contains('is-turning'), props: [...props] });
        };
        const t0 = performance.now();
        const start = to === 'back' ? 0 : -180;
        let sent = -1;
        lab.turn(to);
        sample(0);
        let rest = 0;
        /* a frame is stamped with the time the browser gives it (the time its moves are drawn for) */
        const tick = (now: number): void => {
          const t = now - t0;
          if (reverseAt != null && sent < 0 && Math.abs((angle() ?? start) - start) >= reverseAt) {
            sent = t;
            lab.turn(to === 'back' ? 'front' : 'back');
          }
          sample(t);
          const f = frames[frames.length - 1];
          rest = f && !f.turning && f.angle == null ? rest + 1 : 0;
          if (rest >= 3 || t > 2000) done({ frames, sent });
          else requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      }),
    { to, reverseAt },
  );
}
/* when the card is at rest after `from` ms, on the clock a move runs by: the time between two frames drawn, counted up
   to 64 ms (the engine's own step: a browser that stalls, as one does under a full parallel run, holds the move
   rather than letting it leap) */
function restsAt(frames: Frame[], from = 0): number {
  let clock = 0;
  for (let i = 1; i < frames.length; i++) {
    const f = frames[i];
    const p = frames[i - 1];
    if (!f || !p || f.t < from) continue;
    clock += Math.min(64, f.t - Math.max(p.t, from));
    if (!f.turning && f.angle == null) return clock;
  }
  return Infinity;
}
/* the times the card's angle changes its way (by more than half a degree): a turn on a spring from rest goes one way,
   passes its side a little and comes back (one change); sent back half way, one more. A turn that started again from
   its side, or leapt to its end, would show more */
function turns(frames: Frame[]): number {
  const a = frames.map((f) => f.angle).filter((x): x is number => x != null);
  let way = 0;
  let n = 0;
  let at = a[0] ?? 0;
  for (const x of a.slice(1)) {
    if (Math.abs(x - at) < 0.5) continue;
    const w = Math.sign(x - at);
    if (way && w !== way) n++;
    way = w;
    at = x;
  }
  return n;
}
/* the old card turned to a side and come to rest (a card drawn under a turn is rasterized as it was turned) */
async function turnOld(page: Page, to: Spec['side']): Promise<void> {
  await page.evaluate((to) => {
    const el = document.querySelector<HTMLElement>('#host .ipc');
    if (!el || !window.Card) throw new Error('no card');
    window.Card.flip(el, to);
  }, to);
  await page.waitForTimeout(800);
}

for (const c of [
  { kind: 'prover', id: 'flashprove', size: 'hand' },
  { kind: 'model', id: 'llama-4-maverick', size: 'table' },
] as const)
  for (const to of ['back', 'front'] as const)
    test(`a turn of ${c.kind} ${c.id}, ${c.size}, to its ${to}`, async ({ browser }) => {
      const from: Spec['side'] = to === 'back' ? 'front' : 'back';
      const a = await browser.newPage();
      const b = await browser.newPage();
      await Promise.all([openOld(a), openNew(b)]);
      /* the old card turned the same way: the picture the turn ends on */
      await drawOld(a, { ...c, side: from });
      await a.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      await turnOld(a, to);
      await drawNew(b, { ...c, side: from });
      const frames = (): Promise<void> =>
        new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())));
      await b.evaluate(frames);
      const run = await film(b, to);
      const f = run.frames;
      const start = to === 'back' ? 0 : -180;
      const end = to === 'back' ? -180 : 0;
      /* it starts where the card was: the first frame drawn is the side it leaves */
      expect(f[0]?.angle).toBeCloseTo(start, 0);
      expect(f[0]?.turning).toBe(true);
      /* it turns the whole way, no frame jumps, it comes back by little past its side, and it is at rest within 500 ms */
      expect(turns(f)).toBeLessThanOrEqual(1);
      const angles = f.map((x) => x.angle).filter((x): x is number => x != null);
      /* (the spring rests within 0.2 degree of its side; a browser under load may skip a frame or two before that) */
      expect(Math.min(...angles.map((x) => Math.abs(x - end)))).toBeLessThan(3);
      expect(Math.max(...angles.map((x) => (to === 'back' ? -x - 180 : x)))).toBeLessThan(8);
      expect(restsAt(f)).toBeLessThan(500);
      /* transform and opacity only */
      expect([...new Set(f.flatMap((x) => x.props))].sort()).toEqual(['opacity', 'transform']);
      /* at rest: the old card's picture of that side, and no style left on the card */
      expect(await b.locator('#host [style]').count()).toBe(0);
      if (!redrawn({ ...c, side: to })) {
        reference(`card-turned-${c.kind}-${c.id}-${to}.png`, await stable(a, 'allow'));
        await looksAsReference(b.locator('#host'), `card-turned-${c.kind}-${c.id}-${to}.png`, {
          animations: 'allow',
        });
      }
      await Promise.all([a.close(), b.close()]);
    });

test('a turn sent back half way comes back from where it is', async ({ browser }) => {
  const b = await browser.newPage();
  await openNew(b);
  const spec: Spec = { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' };
  await drawNew(b, spec);
  await b.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const name = 'card-turned-back-half-way.png';
  reference(name, await stable(b, 'allow'));
  const run = await film(b, 'back', 45);
  const f = run.frames;
  expect(run.sent).toBeGreaterThan(0);
  /* it went part of the way, then came back from there: no frame jumps, it never reached the back */
  const went = Math.min(...f.map((x) => x.angle ?? 0));
  expect(went).toBeLessThan(-10);
  expect(went).toBeGreaterThan(-170);
  expect(turns(f)).toBeLessThanOrEqual(2);
  /* at rest within 500 ms of the second gesture, with the same front as before the turn */
  expect(restsAt(f, run.sent)).toBeLessThan(500);
  expect(await b.locator('#host [style]').count()).toBe(0);
  await looksAsReference(b.locator('#host'), name, { animations: 'allow' });
  await b.close();
});

test.describe('under reduced motion', () => {
  test('a turn is quiet: the card is on its other side in the frame that asks for it', async ({ browser }) => {
    const ctx = await browser.newContext({ reducedMotion: 'reduce', viewport: { width: 1200, height: 900 } });
    const b = await ctx.newPage();
    await openNew(b);
    await drawNew(b, { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' });
    const run = await film(b, 'back');
    expect(run.frames.every((x) => x.angle == null && !x.turning && x.props.length === 0)).toBe(true);
    await ctx.close();
  });
});

/* ---------- the card at work: a mark, the parts shown, another record, the pointer ---------- */
type Act = { old: string; new: Parameters<NonNullable<Window['lab']>['set']>[0] };
const WORK: { name: string; spec: Spec; acts: Act[]; wait: number }[] = [
  {
    name: 'mark-band',
    spec: { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' },
    acts: [{ old: 'Card.mark(el, "proving")', new: { mark: 'proving' } }],
    wait: 400,
  },
  {
    name: 'mark-moves',
    spec: { kind: 'prover', id: 'sash', size: 'table', side: 'front' },
    acts: [
      { old: 'Card.mark(el, "proof-size")', new: { mark: 'proof-size' } },
      { old: 'Card.mark(el, "criterion:machine_checked")', new: { mark: 'criterion:machine_checked' } },
    ],
    wait: 500,
  },
  {
    name: 'mark-back',
    spec: { kind: 'prover', id: 'sash', size: 'hand', side: 'back' },
    acts: [{ old: 'Card.mark(el, "pin")', new: { mark: 'pin' } }],
    wait: 400,
  },
  {
    name: 'mark-model',
    spec: { kind: 'model', id: 'llama-4-maverick', size: 'hand', side: 'front' },
    acts: [{ old: 'Card.mark(el, "imprint")', new: { mark: 'imprint' } }],
    wait: 400,
  },
  {
    name: 'show',
    spec: { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' },
    acts: [
      { old: 'Card.show(el, ["name", "proving"])', new: { show: ['name', 'proving'] } },
      {
        old: 'Card.show(el, ["name", "proving", "criterion:unforgeable"])',
        new: { show: ['name', 'proving', 'criterion:unforgeable'] },
      },
    ],
    wait: 700,
  },
  {
    name: 'update',
    spec: { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' },
    acts: [
      { old: 'Card.update(el, IP.rungs.flatMap((r) => r.systems).find((s) => s.id === "sash"))', new: { id: 'sash' } },
    ],
    wait: 1400,
  },
  {
    name: 'size',
    spec: { kind: 'prover', id: 'sash', size: 'table', side: 'front' },
    acts: [{ old: 'Card.size(el, "hand")', new: { size: 'hand' } }],
    wait: 300,
  },
  {
    name: 'update-back',
    spec: { kind: 'prover', id: 'sash', size: 'table', side: 'back' },
    acts: [
      {
        old: 'Card.update(el, IP.rungs.flatMap((r) => r.systems).find((s) => s.id === "flashprove"))',
        new: { id: 'flashprove' },
      },
    ],
    wait: 1400,
  },
];
for (const w of WORK)
  test(`at work: ${w.name}`, async ({ browser }) => {
    const a = await browser.newPage();
    const b = await browser.newPage();
    await Promise.all([openOld(a), openNew(b)]);
    await drawOld(a, w.spec);
    await drawNew(b, w.spec);
    const frames = (): Promise<void> =>
      new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())));
    await Promise.all([a.evaluate(frames), b.evaluate(frames)]);
    for (const act of w.acts) {
      await a.evaluate((code) => {
        const el = document.querySelector('#host .ipc');
        /* the old app's own call, as a view makes it */
        new Function('el', code)(el);
      }, act.old);
      await b.evaluate((o) => window.lab?.set(o), act.new);
      await Promise.all([a.evaluate(frames), b.evaluate(frames)]);
    }
    await Promise.all([a.waitForTimeout(w.wait), b.waitForTimeout(w.wait)]);
    const name = `card-work-${w.name}.png`;
    if (!redrawn(w.spec)) {
      reference(name, await stable(a, 'allow'));
      await looksAsReference(b.locator('#host'), name, { animations: 'allow' });
    } else {
      /* a redrawn face has no old picture: the new card is held to what the acts asked of it */
      const end: Act['new'] = Object.assign({}, ...w.acts.map((x) => x.new));
      const id = end.id ?? w.spec.id;
      const got = await b.evaluate((side) => {
        const card = document.querySelector<HTMLElement>('#host .ipc');
        const face = card?.querySelector(`.ipc-${side}`);
        const named = (sel: string): string[] =>
          [...(face?.querySelectorAll(sel) ?? [])].map((n) => n.getAttribute('data-part') ?? '');
        return {
          id: card?.dataset['id'],
          size: card?.dataset['size'],
          name: face?.querySelector('.ipc-name')?.textContent,
          marked: named('[data-part].is-marked'),
          printed: named('[data-part]:not(.is-unprinted)'),
        };
      }, w.spec.side);
      const rec = (ownIp() as IPShape).rungs.flatMap((r) => r.systems).find((s) => s.id === id);
      expect(got).toMatchObject({ id, size: end.size ?? w.spec.size, name: rec?.name });
      if (end.mark) expect(got.marked).toEqual([end.mark]);
      if (end.show) expect(got.printed).toEqual(expect.arrayContaining(end.show));
      if (end.show) expect(got.printed.length).toBeLessThan(10);
    }
    await Promise.all([a.close(), b.close()]);
  });

/* the part under the pointer, told only once the pointer has really moved over the card, then as it crosses parts:
   wherever the pointer stands inside a part and more than a pixel from the edge of every part, the card has told the
   innermost part under it last (on an edge, a hundredth of a px of type decides, which no reader sees). Held to the
   card's own print, not the old card's: a prover's front is redrawn (redrawn) */
test('the part under the pointer', async ({ browser }) => {
  const b = await browser.newPage();
  await openNew(b);
  await drawNew(b, { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' });
  const path = [
    [100, 60],
    [120, 120],
    [200, 250],
    [300, 380],
    [80, 470],
    [300, 560],
    [200, 700],
    [700, 500],
  ] as const;
  /* the pointer moved in four steps a leg, and at each step: the part told last, the innermost part under it, and how
     near a part's edge it is */
  type Step = { told: string; under: string | null; edge: number };
  const steps: Step[] = [];
  let at: readonly [number, number] = [0, 0];
  for (const to of path) {
    for (let k = 1; k <= 4; k++) {
      const x = at[0] + ((to[0] - at[0]) * k) / 4;
      const y = at[1] + ((to[1] - at[1]) * k) / 4;
      await b.mouse.move(x, y);
      const seen = await b.evaluate(
        ([x, y]) => {
          let edge = Infinity;
          let under: { part: string; area: number } | null = null;
          for (const n of document.querySelectorAll('#host .ipc-front [data-part]')) {
            const r = n.getBoundingClientRect();
            const dx = Math.max(r.left - x, x - r.right);
            const dy = Math.max(r.top - y, y - r.bottom);
            const inside = dx <= 0 && dy <= 0;
            edge = Math.min(edge, Math.abs(inside ? Math.max(dx, dy) : Math.hypot(Math.max(dx, 0), Math.max(dy, 0))));
            const area = r.width * r.height;
            if (inside && (!under || area < under.area)) under = { part: n.getAttribute('data-part') ?? '', area };
          }
          return { edge, under: under?.part ?? null, told: String(window.lab?.told.at(-1) ?? 'nothing yet') };
        },
        [x, y] as const,
      );
      steps.push(seen);
    }
    at = to;
  }
  const apart = steps.flatMap((s, i) =>
    s.under && s.edge > 1 && s.told !== 'nothing yet' && s.told !== s.under
      ? [`step ${i}: told ${s.told}, under ${s.under}`]
      : [],
  );
  expect(apart).toEqual([]);
  /* nothing is told before the pointer has moved over the card, and something is from then on */
  expect(steps.findIndex((s) => s.told !== 'nothing yet')).toBeLessThan(8);
  expect(new Set(steps.map((s) => s.told)).size).toBeGreaterThan(4);
  await b.close();
});

/* a card answering the pointer follows it all the way: swept from its left edge to its right, it leans the other way
   once there (the spring is sent on at every move of the pointer, and every send is drawn) */
test('a card leans after the pointer across it', async ({ browser }) => {
  const b = await browser.newPage();
  await openNew(b);
  await drawNew(b, { kind: 'prover', id: 'flashprove', size: 'table', side: 'front' });
  const box = await b.locator('#host .ipc').boundingBox();
  if (!box) throw new Error('no card');
  const y = box.y + box.height / 2;
  const lean = (): Promise<number> =>
    b.evaluate(() => {
      const t = document.querySelector<HTMLElement>('#host .ipc-tilt')?.style.transform ?? '';
      return Number(/rotateY\((-?[\d.]+)deg\)/.exec(t)?.[1] ?? 0);
    });
  await b.mouse.move(box.x + 2, y);
  await b.waitForTimeout(200);
  const left = await lean();
  for (let k = 1; k <= 20; k++) {
    await b.mouse.move(box.x + 2 + ((box.width - 4) * k) / 20, y);
    await b.waitForTimeout(16);
  }
  await b.waitForTimeout(300);
  const right = await lean();
  expect(left).toBeLessThan(-2);
  expect(right).toBeGreaterThan(2);
  await b.close();
});

/* Every card the data holds, at every size: what the old card fitted in this browser (its own canvas measured the
   type) is what the new card prints here (one table of the faces, Chrome's). The words of the print with their line
   breaks are the same; how each name is set (long, on two lines) is the same; the type sizes of the print (every
   element whose size is not its parent's: a name, a lead, the figures of a row, a small card's name) and the width of a small card's figure block are within SIZE_OFF of the old card's (another engine's canvas sets the
   faces up to 1.5% apart from Chrome's: no one sees a size 2% apart). */
const SIZE_OFF = 0.02;
type Fit = { sizes: { what: string; px: number | null }[]; text: string };
async function fitOf(page: Page): Promise<Fit> {
  return page.evaluate(() => {
    /* the print: the layers the card is drawn in (its control and the sentence that describes it print nothing) */
    const card = document.querySelector('#host .ipc > .ipc-tilt');
    if (!card) throw new Error('no card');
    const sizes: { what: string; px: number | null }[] = [];
    for (const el of card.querySelectorAll('*')) {
      const parent = el.parentElement;
      /* the old unprinted side's texture (the word repeated, drawn from an attribute) printed no words */
      if (!parent || el.classList.contains('ipc-tex')) continue;
      const own = getComputedStyle(el);
      const cls = [...el.classList].filter((c) => !/^v[0-9a-z]+$/.test(c)).join('.');
      if (own.fontSize !== getComputedStyle(parent).fontSize)
        sizes.push({ what: `${cls} size`, px: Number.parseFloat(own.fontSize) });
      if (el.classList.contains('ipc-mf')) sizes.push({ what: `${cls} width`, px: Number.parseFloat(own.width) });
      if (el.classList.contains('ipc-name')) sizes.push({ what: cls, px: null });
    }
    /* the old card's markup is a template: its indentation between elements is not words */
    const text = (n: Node): string => {
      if (n.nodeType === Node.TEXT_NODE) return /^\s*\n\s*$/.test(n.nodeValue ?? '') ? '' : (n.nodeValue ?? '');
      return n.nodeName === 'BR' ? '\n' : [...n.childNodes].map(text).join('');
    };
    return { sizes, text: text(card) };
  });
}
const near = (a: Fit['sizes'][number], b: Fit['sizes'][number]): boolean =>
  a.what === b.what && (a.px === null || b.px === null ? a.px === b.px : Math.abs(a.px - b.px) <= SIZE_OFF * b.px);
const shown = (f: Fit): string => f.sizes.map((x) => (x.px === null ? x.what : `${x.what} ${x.px}`)).join(', ');
/* the sizes of a fit that a redrawn face shares with the old one: its name, its lead and its row of figures */
const fitted = (f: Fit): Fit => ({
  text: '',
  sizes: f.sizes.filter((x) => /^ipc-(name|lead|v|fl|x|figs|fig)\b/.test(x.what)),
});
/* every card of the data the two pages hold, at every size: the cards whose fit differs, and how */
async function fitsApart(a: Page, b: Page): Promise<string[]> {
  const ids = await a.evaluate(() => {
    const IP = window.IP;
    if (!IP) throw new Error('the old app is not drawn');
    return {
      prover: IP.rungs.flatMap((r) => r.systems.map((s) => s.id)),
      model: IP.rungs.map((r) => r.id),
      notrun: IP.not_run.map((n) => n.id),
      pile: ['not-run'],
    };
  });
  expect(ids.prover.length).toBeGreaterThan(0);
  const off: string[] = [];
  for (const kind of ['prover', 'model', 'notrun', 'pile'] as const)
    for (const id of ids[kind])
      for (const size of ['hand', 'table', 'mini', 'plate'] as const) {
        const s: Spec = { kind, id, size, side: 'front' };
        await drawOld(a, s);
        await drawNew(b, s);
        const [drawnOld, drawnNow] = await Promise.all([fitOf(a), fitOf(b)]);
        /* a redrawn face prints other words: its name, lead and figures are still set as the old card set them */
        const old = redrawn(s) ? fitted(drawnOld) : drawnOld;
        const now = redrawn(s) ? fitted(drawnNow) : drawnNow;
        const at = `${s.kind} ${s.id} ${s.size}`;
        if (!redrawn(s) && now.text !== old.text)
          off.push(`${at}: the words\n  old ${JSON.stringify(old.text)}\n  new ${JSON.stringify(now.text)}`);
        if (now.sizes.length !== old.sizes.length || now.sizes.some((x, i) => !near(x, old.sizes[i] ?? x)))
          off.push(`${at}: the sizes\n  old ${shown(old)}\n  new ${shown(now)}`);
      }
  return off;
}
test('every card at every size: fitted as the old card fitted it in this browser', async ({ browser }) => {
  const a = await browser.newPage();
  const b = await browser.newPage();
  await Promise.all([openOld(a), openNew(b)]);
  expect(await fitsApart(a, b)).toEqual([]);
  await Promise.all([a.close(), b.close()]);
});

/* The table's widths scale with the size only where the engine sets a text at its geometric widths: Chrome on Linux
   with hinting on rounds each advance to a whole pixel at the size drawn, and the fitted lines ran up to 17 px past
   their box there. Every text of every kind of card is set so. */
test('every text of a card is set at its geometric widths, as the table measures it', async ({ browser }) => {
  const b = await browser.newPage();
  await openNew(b);
  for (const s of [
    { kind: 'prover', id: 'flashprove', size: 'hand', side: 'front' },
    { kind: 'prover', id: 'flashprove', size: 'table', side: 'back' },
    { kind: 'model', id: 'llama-4-maverick', size: 'mini', side: 'front' },
    { kind: 'pile', id: 'not-run', size: 'plate', side: 'front' },
  ] as const) {
    await drawNew(b, s);
    const other = await b.evaluate(() =>
      [...document.querySelectorAll('#host .ipc, #host .ipc *')]
        .filter((e) => [...e.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && n.nodeValue?.trim()))
        .map((e) => getComputedStyle(e).textRendering.toLowerCase())
        .filter((t) => t !== 'geometricprecision'),
    );
    expect(other, `${s.kind} ${s.size}`).toEqual([]);
  }
  await b.close();
});

/* The same cards with other words and figures, so that the fit meets more lines than the data's: every name, model,
   question, reason and figure drawn at random (a seed a board), set by both cards in this browser. The letters are
   the data's own; the ones that kern the most (A T V W Y f r t v y, and at a space) are drawn more often. */
const LETTERS = 'AAATTVVWWYYLPKXfffrrtttvvyykxeaonsilmhdcugpbwzqj0123456789';
const PUNCT = ['', '', '', '', '-', '.', ',', "'", ':', '*', '&', '(', ')', '/'];
function random(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function wordsOf(r: () => number, key: string): string {
  const pick = <T>(xs: readonly T[]): T => {
    const x = xs[Math.floor(r() * xs.length)];
    if (x === undefined) throw new Error('nothing to pick');
    return x;
  };
  const n = key === 'reason' || key === 'ask' ? 1 + Math.floor(r() * 6) : 1 + Math.floor(r() * 3);
  const out: string[] = [];
  for (let i = 0; i < n; i++) {
    let w = '';
    for (let j = 0, m = 1 + Math.floor(r() * 9); j < m; j++) {
      const c = pick([...LETTERS]);
      w += key === 'reason' || r() < 0.5 ? c.toLowerCase() : c;
    }
    out.push(w + pick(PUNCT));
  }
  const t = out.join(' ');
  return key === 'ask' ? `${t}?` : t;
}
function vary(x: unknown, r: () => number, key = ''): unknown {
  if (Array.isArray(x)) return x.map((v) => vary(v, r, key));
  if (x && typeof x === 'object') return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, vary(v, r, k)]));
  if (typeof x === 'string' && ['name', 'model', 'reason', 'ask'].includes(key)) return wordsOf(r, key);
  if (typeof x === 'number' && key === 'v') return x * 10 ** (r() * 6 - 3);
  if (typeof x === 'number' && key === 'percent') return r() * 100;
  return x;
}
type IPShape = { rungs: { systems: { id: string; name: string }[] }[] };
const ownIp = (): unknown => JSON.parse(readFileSync(path.join(WEB, 'app', 'data', 'ip.json'), 'utf8'));
for (let seed = 1; seed <= 8; seed++)
  test(`every card at every size, other words and figures (board ${seed}): fitted as the old card fitted it`, async ({
    browser,
  }) => {
    const ip = vary(ownIp(), random(seed));
    const a = await browser.newPage();
    const b = await browser.newPage();
    await Promise.all([openOld(a, ip), openNew(b, ip)]);
    expect(await fitsApart(a, b)).toEqual([]);
    await Promise.all([a.close(), b.close()]);
  });
