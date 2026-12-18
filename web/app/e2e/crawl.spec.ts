/* The crawl: every in-app link reachable from the main screens, followed, in Chromium at 1440 by 900. Every address it
   reaches, written in its canonical form (the form the app shows once it has drawn the screen), is in the list of
   addresses (addresses.ts). A link written another way is followed to the address the app shows for it. */
import { ALL } from './addresses';
import { at, expect, linksOf, test, url } from './site';

const MAIN = [
  '/',
  '/axes/size/total',
  '/side',
  '/side/flashprove/sash',
  '/not-run',
  '/m/llama-4-maverick',
  '/p/flashprove',
  '/learn',
  '/rules',
  '/about',
  '/glossary',
  '/autoresearch',
  '/nothing-here',
];

test.use({ viewport: { width: 1440, height: 900 } });

test('the crawl reaches no address outside the list', async ({ page, errors, browserName }) => {
  test.skip(browserName !== 'chromium', 'the crawl runs in Chromium');
  test.setTimeout(10 * 60_000);
  const seen = new Set<string>(),
    canon = new Map<string, string>(),
    from = new Map<string, string>();
  const queue = [...MAIN],
    outside: string[] = [],
    failed: string[] = [];
  /* the screen drawn for an address, as a reader who types it: its canonical form and its links */
  const open = async (address: string): Promise<{ shown: string; links: string[] }> => {
    const before = errors.length;
    await page.goto(url(address));
    await page.waitForFunction(
      () => document.fonts.status === 'loaded' && (document.getElementById('stage')?.childElementCount ?? 0) > 0,
    );
    await page.waitForTimeout(120);
    if (errors.length > before) failed.push(`${address}: ${errors.slice(before).join(' | ')}`);
    return { shown: at(page), links: await linksOf(page) };
  };
  while (queue.length > 0 && seen.size < 2000) {
    const a = queue.shift();
    if (a === undefined || seen.has(a)) continue;
    seen.add(a);
    const { shown, links } = await open(a);
    canon.set(a, shown);
    if (!ALL.has(shown)) outside.push(`${a} (shown as ${shown}, linked from ${from.get(a) ?? 'the start'})`);
    for (const l of links)
      if (!seen.has(l)) {
        if (!from.has(l)) from.set(l, shown);
        queue.push(l);
      }
  }
  const reached = new Set(canon.values());
  console.log(`crawl: ${seen.size} links followed, ${reached.size} addresses reached, of ${ALL.size} listed`);
  expect(outside, 'addresses reached that the list does not hold').toEqual([]);
  expect(failed, 'errors on the way').toEqual([]);
  expect(reached.size).toBeGreaterThan(200);
});
