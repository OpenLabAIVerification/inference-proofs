/* A criterion's row on a card opens that criterion on the prover's page: by pointer, by touch and by the keys, on the
   home and side by side. A press anywhere else on the card does what the card does. */
import type { Page } from '@playwright/test';
import { at, clickPart, expect, settled, test, visit } from './site';

const card = (id: string): string => `#stage .ipc[data-key="card:${id}"][data-size="table"]`;
const row = (id: string, part: string): string => `${card(id)} .ipc-front [data-part="${part}"]`;

/* the criterion the page has open, in the window */
async function opened(page: Page, address: string): Promise<void> {
  await expect.poll(() => at(page)).toBe(address);
  await settled(page);
  const open = page.locator('#stage .prover-crs [data-part].is-open').first();
  await expect(open).toBeInViewport();
  expect(at(page)).toBe(address);
}

test.describe('on the home', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('the pointer: each row lies under the foil and opens its criterion', async ({ page, errors }) => {
    await visit(page, '/');
    const rows = [
      ['criterion:unforgeable', 'integrity'],
      ['criterion:machine_checked', 'formally-verified'],
      ['criterion:no_trusted_party', 'trust-assumptions'],
    ] as const;
    for (const [part, slug] of rows) {
      const box = await page.locator(row('sash', part)).boundingBox();
      if (!box) throw new Error(part);
      await page.mouse.move(box.x + 30, box.y + 4);
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await expect(page.locator(row('sash', part))).toHaveClass(/is-marked/);
      await clickPart(page, row('sash', part));
      await opened(page, `/p/sash/criteria/${slug}`);
      await page.goBack();
      await expect.poll(() => at(page)).toBe('/');
      await settled(page);
    }
    expect(errors).toEqual([]);
  });

  test('the pointer elsewhere on the card opens the page, and marks nothing', async ({ page, errors }) => {
    await visit(page, '/');
    const box = await page.locator(row('sash', 'proving')).boundingBox();
    if (!box) throw new Error('proving');
    await page.mouse.move(box.x + 30, box.y + 30);
    await page.mouse.move(box.x + 60, box.y + 40);
    await expect(page.locator(`${card('sash')} .is-marked`)).toHaveCount(0);
    await clickPart(page, row('sash', 'proving'));
    await expect.poll(() => at(page)).toBe('/p/sash');
    expect(errors).toEqual([]);
  });

  test('the keys: a link a criterion after the card, its row marked while it holds them', async ({ page, errors }) => {
    await visit(page, '/');
    await page.locator(`${card('flashprove')} > .ipc-hit`).focus();
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    const link = page.locator(`${card('flashprove')} > .ipc-go`).nth(1);
    await expect(link).toBeFocused();
    await expect(link).toHaveAccessibleName('Confidentiality: Mostly met');
    await expect(page.locator(row('flashprove', 'criterion:weights_hidden'))).toHaveClass(/is-marked/);
    await page.keyboard.press('Enter');
    await opened(page, '/p/flashprove/criteria/confidentiality');
    expect(errors).toEqual([]);
  });
});

test.describe('an earlier version', () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test('its last line opens the current one, on the home by pointer and by the keys, and on its own page', async ({
    page,
    errors,
  }) => {
    await visit(page, '/');
    await clickPart(page, row('flashprove-1', 'version'));
    await expect.poll(() => at(page)).toBe('/p/flashprove');
    await page.goBack();
    await expect.poll(() => at(page)).toBe('/');
    await settled(page);
    await page
      .locator(`${card('flashprove-1')} > .ipc-go`)
      .last()
      .focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => at(page)).toBe('/p/flashprove');
    await visit(page, '/p/flashprove-1');
    await clickPart(page, '.prover-held .ipc-front [data-part="version"]');
    await expect.poll(() => at(page)).toBe('/p/flashprove');
    expect(errors).toEqual([]);
  });
  test('the rest of its card opens its own page', async ({ page, errors }) => {
    await visit(page, '/');
    await clickPart(page, row('flashprove-1', 'proving'));
    await expect.poll(() => at(page)).toBe('/p/flashprove-1');
    expect(errors).toEqual([]);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  test('a tap on a row opens its criterion', async ({ page, errors }) => {
    await visit(page, '/');
    const at0 = page.locator(row('zkvm-inference', 'criterion:weights_hidden'));
    await at0.scrollIntoViewIfNeeded();
    const box = await at0.boundingBox();
    if (!box) throw new Error('no row');
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
    await opened(page, '/p/zkvm-inference/criteria/confidentiality');
    expect(errors).toEqual([]);
  });
});

test.describe('elsewhere', () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test('side by side: a row opens its criterion, the rest of the card turns it', async ({ page, errors }) => {
    await visit(page, '/side/zkvm-inference/deepprove');
    const front = '#stage [data-slot="a"] .ipc[data-size="hand"] .ipc-front';
    await clickPart(page, `${front} [data-part="proving"]`);
    await expect.poll(() => at(page)).toBe('/side/zkvm-inference/deepprove?back=1');
    await visit(page, '/side/zkvm-inference/deepprove');
    await clickPart(page, `${front} [data-part="criterion:weights_hidden"]`);
    await opened(page, '/p/zkvm-inference/criteria/confidentiality');
    expect(errors).toEqual([]);
  });
  test('the card held on the prover’s page opens the criterion there', async ({ page, errors }) => {
    await visit(page, '/p/flashprove');
    await clickPart(page, '.prover-held .ipc-front [data-part="criterion:machine_checked"]');
    await opened(page, '/p/flashprove/criteria/formally-verified');
    expect(errors).toEqual([]);
  });
});
