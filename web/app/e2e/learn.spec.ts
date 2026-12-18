/* Learn, as a reader walks it (js/learn.js): what each gesture does to the address and to the history, against the old
   app and the new. A step is one entry of the history and Previous is the way back; a turn, another prover, the rule
   opened replace the address; a step a prover has no figure for is passed over; the card's parts lead to their steps;
   an article's contents move the page, not the address. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { at, clickPart, expect, historyLength, scrollY, settled, TARGET, test, visit, WEB } from './site';

test.use({ viewport: { width: 1440, height: 900 } });

test('Next is a step of the history; Previous goes one step back', async ({ page, errors }) => {
  await visit(page, '/learn/request?prover=flashprove');
  const n = await historyLength(page);
  await page.locator('#stage .learn-next').click();
  await expect.poll(() => at(page)).toBe('/learn/serving?prover=flashprove');
  await settled(page, 500);
  expect(await historyLength(page)).toBe(n + 1);
  await page.locator('#stage .learn-prev').click();
  await expect.poll(() => at(page)).toBe('/learn/request?prover=flashprove');
  await settled(page, 500);
  /* Forward still holds the step left */
  await page.goForward();
  await expect.poll(() => at(page)).toBe('/learn/serving?prover=flashprove');
  expect(errors).toEqual([]);
});

test('a step this prover has no figure for is passed over; its tab still opens it', async ({ page, errors }) => {
  /* FlashProve's verify time is not measured */
  await visit(page, '/learn/proof-size?prover=flashprove');
  await expect(page.locator('#stage .learn-tab', { hasText: 'not measured' })).toHaveCount(1);
  await page.locator('#stage .learn-next').click();
  await expect.poll(() => at(page)).toBe('/learn/fidelity?prover=flashprove');
  await settled(page, 500);
  await page.locator('#stage .learn-tab', { hasText: 'Verify time' }).click();
  await expect.poll(() => at(page)).toBe('/learn/checking?prover=flashprove');
  expect(errors).toEqual([]);
});

test('a turn replaces the address with the side up; Back and Forward keep it', async ({ page, errors }) => {
  await visit(page, '/learn/proving?prover=flashprove');
  const n = await historyLength(page);
  const turn = page.locator('#stage .learn-turn');
  await expect(turn).toHaveAttribute('aria-pressed', 'false');
  await turn.click();
  await expect.poll(() => at(page)).toBe('/learn/proving?prover=flashprove&side=back');
  await expect(turn).toHaveAttribute('aria-pressed', 'true');
  expect(await historyLength(page)).toBe(n);
  await expect(page.locator('#stage .learn-cardbox .ipc')).toHaveAttribute('data-side', 'back');
  await page.locator('#stage .learn-next').click();
  await expect.poll(() => at(page)).toBe('/learn/writing?prover=flashprove');
  await settled(page, 600);
  await page.goBack();
  await expect.poll(() => at(page)).toBe('/learn/proving?prover=flashprove&side=back');
  await settled(page, 600);
  await expect(page.locator('#stage .learn-cardbox .ipc')).toHaveAttribute('data-side', 'back');
  expect(errors).toEqual([]);
});

test('another prover replaces the address and keeps the step', async ({ page, errors }) => {
  await visit(page, '/learn/proving?prover=flashprove');
  const n = await historyLength(page);
  await page.locator('#stage .learn-pickb').click();
  await expect(page.locator('#stage .learn-list')).toBeVisible();
  await page.locator('#stage .learn-list [data-prover="sash"]').click();
  await expect.poll(() => at(page)).toBe('/learn/proving?prover=sash');
  await settled(page, 600);
  await expect(page.locator('#stage .learn-list')).toBeHidden();
  await expect(page.locator('#stage .learn-pickb b')).toHaveText('SASH');
  expect(await historyLength(page)).toBe(n);
  expect(errors).toEqual([]);
});

test('the rule opens and closes in place, the address replaced', async ({ page, errors }) => {
  await visit(page, '/learn/model-check?prover=sash');
  const n = await historyLength(page);
  await page.locator('#stage .learn-why summary').click();
  await expect.poll(() => at(page)).toBe('/learn/model-check?prover=sash&open=rule');
  await expect(page.locator('#stage .learn-whyb dt').first()).toHaveText('Passes when');
  await page.locator('#stage .learn-why summary').click();
  await expect.poll(() => at(page)).toBe('/learn/model-check?prover=sash');
  expect(await historyLength(page)).toBe(n);
  await visit(page, '/learn/integrity?prover=flashprove&open=rule');
  await expect(page.locator('#stage .learn-why')).toHaveAttribute('open', '');
  expect(errors).toEqual([]);
});

test('a printed part of the card leads to its step', async ({ page, errors }) => {
  await visit(page, '/learn/fidelity?prover=flashprove');
  await clickPart(page, '#stage .learn-cardbox [data-part="proof-size"]');
  await expect.poll(() => at(page)).toBe('/learn/proof-size?prover=flashprove');
  expect(errors).toEqual([]);
});

test('the card is printed part by part: what a step has not reached is not printed', async ({ page, errors }) => {
  await visit(page, '/learn/request?prover=flashprove');
  const card = page.locator('#stage .learn-cardbox .ipc');
  const field = card.locator('[data-part="proving"]');
  await expect(field).toHaveClass(/is-unprinted/);
  await expect(field.locator('[data-part="model"]')).not.toHaveClass(/is-unprinted/);
  await expect(field.locator('.ipc-field-title')).toHaveCSS('opacity', '1');
  await visit(page, '/learn/proving?prover=flashprove');
  await expect(card.locator('[data-part="proving"]')).not.toHaveClass(/is-unprinted/);
  await expect(card.locator('[data-part="proof-size"]')).toHaveClass(/is-unprinted/);
  await page.locator('#stage .learn-next').click();
  await expect.poll(() => at(page)).toBe('/learn/writing?prover=flashprove');
  await settled(page, 700);
  await expect(card).toHaveAttribute('data-side', 'back');
  await expect(card.locator('.ipc-back [data-part="total"]')).not.toHaveClass(/is-unprinted/);
  await expect(card.locator('.ipc-back [data-part="one-time"]')).toHaveClass(/is-unprinted/);
  expect(errors).toEqual([]);
});

test('the last step: a line of the card pointed at marks its part', async ({ page, errors }) => {
  await visit(page, '/learn/card?prover=flashprove');
  const rows = page.locator('#stage .learn-src');
  expect(await rows.count()).toBeGreaterThan(4);
  await rows.nth(1).hover();
  await expect(rows.nth(1)).toHaveClass(/is-on/);
  await expect(page.locator('#stage .learn-cardbox .ipc')).toHaveClass(/has-mark/);
  expect(errors).toEqual([]);
});

test('an article: a section of the contents moves the page, not the address', async ({ page, errors }) => {
  await visit(page, '/learn/read/method');
  const y0 = await scrollY(page);
  await page.locator('#stage .learn-toc a[data-sec]').nth(2).click();
  await settled(page, 700);
  expect(at(page)).toBe('/learn/read/method');
  expect(await scrollY(page)).toBeGreaterThan(y0);
  await expect(page.locator('#stage .learn-article section h2').nth(2)).toBeFocused();
  expect(errors).toEqual([]);
});

test('the last step names each line in its own case, set in capitals by the style sheet', async ({ page, errors }) => {
  await visit(page, '/learn/card?prover=flashprove');
  const name = page.locator('#stage .learn-src[data-part="proof-size"] b');
  await expect(name).toHaveText('Proof size');
  expect(await name.evaluate((e) => getComputedStyle(e).textTransform)).toBe('uppercase');
  expect(errors).toEqual([]);
});

test('on a phone, the foot says a grade is our reading apart from the grade', async ({ page, errors }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await visit(page, '/learn/integrity?prover=flashprove');
  /* the criterion, its grade, and "our reading" on a line of its own under the grade */
  await expect(page.locator('#stage .learn-slot b')).toHaveText('Partly met');
  await expect(page.locator('#stage .learn-slot small')).toHaveText(['Integrity', 'our reading']);
  expect(errors).toEqual([]);
});

/* what stands over the drawing keeps 6 px clear of the head above it: the drawing starts lower when a caption asks
   for it, the cross over the model taken away included */
for (const width of [390, 700, 1440])
  test(`at ${width} px wide the captions over the drawing keep clear of the head`, async ({ page, errors }) => {
    await page.setViewportSize({ width, height: 844 });
    for (const address of ['/learn/verify-check?prover=sash', '/learn/model-check?prover=sash']) {
      await visit(page, address);
      const gaps = await page.evaluate(() => {
        const head = document.querySelector('#stage .learn-head')?.getBoundingClientRect().bottom ?? 0;
        return [...document.querySelectorAll('#stage .learn-draw :is(.learn-altlab, .learn-verdict)')].map((e) => ({
          text: e.textContent,
          gap: e.getBoundingClientRect().top - head,
        }));
      });
      expect(gaps.length, address).toBeGreaterThan(0);
      for (const g of gaps) expect(g.gap, `${address}: ${g.text}`).toBeGreaterThanOrEqual(5.5);
    }
    expect(errors).toEqual([]);
  });

test('the pages written by the server hold no style attribute', async () => {
  test.skip(TARGET === 'old', 'the old app wrote style attributes');
  for (const a of ['learn', 'learn/request', 'learn/proving', 'learn/reply-check', 'learn/card', 'learn/read/method']) {
    const page = readFileSync(path.join(WEB, 'app', 'dist', a, 'index.html'), 'utf8');
    expect(page.match(/<[^>]*\sstyle=[^>]*>/g) ?? [], a).toEqual([]);
  }
});
