/* Paints the share pictures of the provers' pages into public/og/p/ (committed: the host builds with no browser).

   Run from web/, after the data changed or the picture's design did (Share.tsx, share.css):
     npm run cards:og             paints the pictures that are not drawn from the data as it is, removes a picture
                                  no prover has
     npm run cards:og -- --all    paints every picture again
   The browser is Chrome, as for the suite (playwright.config.ts); CARDS_CHROME names another Chromium to run.

   How: Vite loads draw.tsx as the server would, which gives each picture as a whole document and its stamp. A
   picture whose file carries that stamp is left as it is. Another is painted: the document is opened in a window of
   1200 by 630 at two pixels a px, with the faces of public/fonts/ and no script; once the faces are in and every
   line of type is found inside its box, the window is written as a PNG with the stamp in it (png.ts).
   share.test.ts fails on a picture that is missing, stale or left over, and names this command. */
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Page } from '@playwright/test';
import { createServer } from 'vite';
import { stamped, stampOf } from './png.ts';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP = path.resolve(HERE, '..', '..');
const PUBLIC = path.join(APP, 'public');
const ORIGIN = 'http://share.test';

type Picture = { id: string; file: string; html: string; stamp: string };
type Draw = {
  pictures(dir: string): Picture[];
  FOLDER: string;
  SIZE: { width: number; height: number; scale: number };
};
const isDraw = (m: unknown): m is Draw =>
  typeof m === 'object' && m !== null && 'pictures' in m && 'FOLDER' in m && 'SIZE' in m;

/* draw.tsx, loaded as the build's server entry is: its TSX, its sheet as text, the data read from web/app/data */
async function drawn(): Promise<{ list: Picture[]; folder: string; size: Draw['SIZE'] }> {
  const vite = await createServer({
    configFile: path.join(APP, 'vite.config.ts'),
    logLevel: 'error',
    appType: 'custom',
    server: { middlewareMode: true, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  });
  try {
    const m: unknown = await vite.ssrLoadModule('/share/draw.tsx');
    if (!isDraw(m)) throw new Error('share/draw.tsx exports pictures, FOLDER and SIZE');
    return { list: m.pictures(path.join(APP, 'data')), folder: m.FOLDER, size: m.SIZE };
  } finally {
    await vite.close();
  }
}

/* What would show as a fault in the picture, found in the page: a face that did not load, a line of type wider than
   its box, a piece of print outside the print's margins, two pieces of one line that meet, a row too low for its
   type. The sizes are fitted from the faces' table (Share.tsx); this holds the fit to what the browser drew. */
function faults(): string[] {
  const out: string[] = [];
  const faces = ['800 20px "Big Shoulders Display"', '900 20px "Big Shoulders Display"', '500 20px "Martian Mono"'];
  for (const f of faces) if (!document.fonts.check(f)) out.push(`the face ${f} is not loaded`);
  const box = (e: Element): DOMRect => e.getBoundingClientRect();
  const said = (e: Element): string => `.${e.className} "${(e.textContent ?? '').slice(0, 40)}"`;
  const root = document.querySelector('.shr');
  const ticket = document.querySelector('.shr-tk');
  if (!root || !ticket) return ['the picture is not drawn'];
  const pad = Number.parseFloat(getComputedStyle(root).getPropertyValue('--pad'));
  const t = box(ticket);
  /* the print's margins: the ticket's sides less its margin, the window's height */
  const edge = { left: t.left + pad, right: t.right - pad, top: 0, bottom: box(root).bottom };
  for (const e of root.querySelectorAll('span, small, b')) {
    if (e.scrollWidth > e.clientWidth + 1) out.push(`${said(e)} is wider than its box`);
    if (e.children.length || !e.textContent) continue;
    const r = box(e);
    /* a capital's side bearing is drawn out of the margin, by design: 0.04 em of the largest size, 8 px */
    if (r.left < edge.left - 8 || r.right > edge.right + 0.5 || r.top < edge.top || r.bottom > edge.bottom)
      out.push(`${said(e)} is outside the print's margins`);
  }
  for (const row of root.querySelectorAll('.shr-hd, .shr-st, .shr-rank, .shr-after, .shr-cr, .shr-gr, .shr-ft')) {
    const kids = [...row.children].filter((k) => !k.matches('.shr-cell'));
    kids.forEach((k, i) => {
      const next = kids[i + 1];
      if (next && box(k).right > box(next).left + 0.5) out.push(`${said(k)} meets ${said(next)}`);
    });
  }
  for (const col of root.querySelectorAll('.shr-field, .shr-side, .shr-crit')) {
    const kids = [...col.children];
    kids.forEach((k, i) => {
      const next = kids[i + 1];
      if (next && box(k).bottom > box(next).top + 0.5) out.push(`${said(k)} runs into ${said(next)}`);
    });
    const last = kids[kids.length - 1];
    if (last && box(last).bottom > box(col).bottom + 0.5) out.push(`${said(last)} runs out of its column`);
  }
  for (const row of root.querySelectorAll('.shr-cr')) {
    const name = row.firstElementChild;
    if (name && box(row).height < box(name).height + 4) out.push(`${said(row)} is too low for its type`);
  }
  return out;
}

async function paint(page: Page, p: Picture, size: Draw['SIZE']): Promise<Buffer> {
  await page.route(`${ORIGIN}/**`, (route) => {
    const at = decodeURIComponent(new URL(route.request().url()).pathname);
    if (at === '/') return route.fulfill({ contentType: 'text/html; charset=utf-8', body: p.html });
    const file = path.join(PUBLIC, 'fonts', path.basename(at));
    if (!at.startsWith('/fonts/') || !existsSync(file)) return route.fulfill({ status: 404, body: 'not found' });
    return route.fulfill({
      contentType: at.endsWith('.css') ? 'text/css' : 'font/woff2',
      body: readFileSync(file),
    });
  });
  await page.goto(`${ORIGIN}/`, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  const found = await page.evaluate(faults);
  if (found.length) throw new Error(`${p.file} would not look right:\n  ${found.join('\n  ')}`);
  const png = await page.screenshot({
    type: 'png',
    clip: { x: 0, y: 0, width: size.width, height: size.height },
    animations: 'disabled',
    caret: 'hide',
    scale: 'device',
  });
  await page.unroute(`${ORIGIN}/**`);
  return stamped(png, p.stamp);
}

async function main(): Promise<void> {
  const all = process.argv.includes('--all');
  const { list, folder, size } = await drawn();
  const dir = path.join(PUBLIC, folder);
  mkdirSync(dir, { recursive: true });
  /* a picture no prover has */
  const kept = new Set(list.map((p) => path.basename(p.file)));
  for (const f of readdirSync(dir)) {
    if (kept.has(f)) continue;
    rmSync(path.join(dir, f));
    console.log(`removed  ${folder}/${f}`);
  }
  const current = (p: Picture): boolean => {
    const file = path.join(PUBLIC, p.file);
    return existsSync(file) && stampOf(readFileSync(file)) === p.stamp;
  };
  const todo = list.filter((p) => all || !current(p));
  for (const p of list) if (!todo.includes(p)) console.log(`current  ${p.file}`);
  if (!todo.length) return;
  const exe = process.env.CARDS_CHROME;
  const browser = await chromium.launch(exe ? { executablePath: exe } : { channel: 'chrome' });
  try {
    const context = await browser.newContext({
      viewport: { width: size.width, height: size.height },
      deviceScaleFactor: size.scale,
    });
    const page = await context.newPage();
    for (const p of todo) {
      writeFileSync(path.join(PUBLIC, p.file), await paint(page, p, size));
      console.log(`painted  ${p.file}`);
    }
  } finally {
    await browser.close();
  }
}

await main();
