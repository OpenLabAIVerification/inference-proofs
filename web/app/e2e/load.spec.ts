/* Every address loads, typed, at 390 by 844: no console error, no page error, no missing file; the stage holds something;
   the page is no wider than the window; no "undefined", "NaN" or "[object Object]" in the text; the document has a
   title. Every address the app writes another way is rewritten as listed (run by hand, not in CI). */
import { ADDRESSES, type Address, REWRITES } from './addresses';
import { at, expect, serve, test, visit } from './site';

const CHUNK = 12;
const chunks = <T>(list: T[], n: number): T[][] => {
  const out: T[][] = [];
  for (let i = 0; i < list.length; i += n) out.push(list.slice(i, i + n));
  return out;
};

test.use({ viewport: { width: 390, height: 844 } });

test.describe('every address loads', () => {
  for (const [n, group] of chunks<Address>(ADDRESSES, CHUNK).entries()) {
    const first = group[0],
      last = group[group.length - 1];
    test(`addresses ${n * CHUNK + 1} to ${n * CHUNK + group.length} (${first?.address} .. ${last?.address})`, async ({
      page,
      errors,
    }) => {
      for (const a of group) {
        const before = errors.length;
        await page.goto('about:blank');
        await visit(page, a.address, 400);
        const seen = await page.evaluate(() => {
          const stage = document.getElementById('stage');
          const text = document.body.innerText;
          return {
            stage: (stage?.innerText ?? '').trim().length,
            wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            bad: text.match(/[^\n]*(\bundefined\b|\bNaN\b|\[object Object\])[^\n]*/g) ?? [],
            title: document.title,
          };
        });
        expect.soft(at(page), `${a.address}: the address shown`).toBe(a.address);
        expect.soft(errors.slice(before), `${a.address}: errors`).toEqual([]);
        expect.soft(seen.stage, `${a.address}: the stage holds text`).toBeGreaterThan(0);
        expect.soft(seen.wide, `${a.address}: wider than the window by`).toBeLessThanOrEqual(0);
        expect.soft(seen.bad, `${a.address}: broken text`).toEqual([]);
        expect.soft(seen.title.trim(), `${a.address}: the document has a title`).not.toBe('');
      }
    });
  }
});

test.describe('an address written another way is rewritten', () => {
  for (const [n, group] of chunks(REWRITES, CHUNK).entries()) {
    test(`rewrites ${n * CHUNK + 1} to ${n * CHUNK + group.length}`, async ({ context }) => {
      /* the length of the history of a tab that opened one canonical address: what each rewrite leaves too */
      const fresh = await context.newPage();
      await serve(fresh);
      await visit(fresh, '/', 50);
      const one = await fresh.evaluate(() => history.length);
      await fresh.close();
      for (const r of group) {
        /* a tab of its own: the rewritten address is the one entry of its history (Back does not show it as typed) */
        const page = await context.newPage();
        const errors = await serve(page);
        await visit(page, r.from, 150);
        expect.soft(at(page), `${r.why}: ${r.from}`).toBe(r.to);
        expect.soft(errors, `${r.from}: errors`).toEqual([]);
        expect.soft(await page.evaluate(() => history.length), `${r.from}: the history`).toBe(one);
        await page.close();
      }
    });
  }
});

/* D1.2: the document title follows the h1 (the h1, then what the screen holds or its place) */
test.describe('the title follows the h1', () => {
  const FOLLOW = [
    '/',
    '/?order=verify',
    '/axes/size/total',
    '/axes/proof/verify',
    '/learn',
    '/nothing-here',
    '/p/nobody',
  ];
  for (const address of FOLLOW)
    test(address, async ({ page, errors }) => {
      await visit(page, address, 200);
      const { h1, title } = await page.evaluate(() => ({
        h1: (document.querySelector('#stage h1')?.textContent ?? '').trim(),
        title: document.title,
      }));
      expect(h1).not.toBe('');
      expect(title.startsWith(`${h1}, `), `"${title}" after "${h1}"`).toBe(true);
      expect(errors).toEqual([]);
    });
});
