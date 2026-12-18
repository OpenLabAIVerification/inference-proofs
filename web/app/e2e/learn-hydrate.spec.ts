/* Nothing of Learn moves at hydration (e2e/png.ts STILL): a page of Learn as the prerender wrote it (scripts off) is the page once the app
   has taken it over (scripts on), at window sizes across both of its forms (two columns; one column under 1100 px wide or
   650 px high; a phone under 761 px) and the drawing's steps of height. Each address is one the prerender wrote (the hub,
   the steps, an article, with no query), so the two pages are the same screen. */
import type { Browser, TestInfo } from '@playwright/test';
import { moved } from './png';
import { expect, serve, settled, TARGET, test, url } from './site';

test.skip(TARGET === 'old', 'the hand-written app is drawn by script only');

const ADDRESSES = [
  '/learn',
  '/learn/request',
  '/learn/proving',
  '/learn/writing',
  '/learn/one-time-work',
  '/learn/model-check',
  '/learn/prompt-check',
  '/learn/reply-check',
  '/learn/verify-check',
  '/learn/fidelity-check',
  '/learn/criteria',
  '/learn/card',
  '/learn/read/method',
];
const WIDTHS = [
  320, 360, 390, 430, 520, 653, 760, 761, 900, 1024, 1099, 1100, 1180, 1181, 1280, 1440, 1700, 1920, 2560,
];
const HEIGHTS = [560, 649, 650, 844, 900, 1000, 1300];

async function shot(browser: Browser, address: string, width: number, height: number, js: boolean): Promise<Buffer> {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, javaScriptEnabled: js });
  try {
    const page = await ctx.newPage();
    const errors = await serve(page);
    /* scripts off, nothing can be asked of the page (Firefox runs no evaluation then): the faces are in once the
       network is idle */
    await page.goto(url(address), { waitUntil: 'networkidle' });
    if (js) await settled(page);
    expect(errors, `${address} at ${width} by ${height}: errors`).toEqual([]);
    return await page.screenshot({ fullPage: true, animations: 'disabled', caret: 'hide' });
  } finally {
    await ctx.close();
  }
}

async function same(browser: Browser, info: TestInfo, address: string, width: number, height: number): Promise<void> {
  const before = await shot(browser, address, width, height, false);
  const after = await shot(browser, address, width, height, true);
  const off = moved(before, after);
  if (off !== null) {
    const name = `${address.replace(/\W+/g, '-')}-${width}x${height}`;
    await info.attach(`${name}-scripts-off.png`, { body: before, contentType: 'image/png' });
    await info.attach(`${name}-hydrated.png`, { body: after, contentType: 'image/png' });
  }
  expect.soft(off, `${address} at ${width} by ${height}: the hydrated page is the prerendered page`).toBeNull();
}

for (const address of ADDRESSES)
  test(`${address}: nothing moves at hydration`, async ({ browser }, info) => {
    test.setTimeout(600_000);
    for (const width of WIDTHS) await same(browser, info, address, width, 900);
    for (const height of HEIGHTS)
      if (height !== 900) for (const width of [390, 1024, 1440]) await same(browser, info, address, width, height);
  });
