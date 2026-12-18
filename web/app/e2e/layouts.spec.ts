/* The three layouts of the table, one switch: "On two axes" leads to the axes shown, else to the axes last drawn, else
   to the first axes. */
import { expect, hrefOf, test, visit } from './site';

test.use({ viewport: { width: 1440, height: 900 } });

const axesLink = '#stage .provers-seg [data-seg="axes"]';

test('on the axes, "On two axes" leads to the axes shown, from the first visit', async ({ page, errors }) => {
  await visit(page, '/axes/proof/verify');
  await expect(page.locator(axesLink)).toHaveAttribute('href', hrefOf('/axes/proof/verify'));
  await page.locator('#stage .provers-seg [data-seg="home"]').click();
  await expect(page.locator(axesLink)).toHaveAttribute('href', hrefOf('/axes/proof/verify'));
  expect(errors).toEqual([]);
});

test('before any axes are drawn, "On two axes" leads to the first axes', async ({ page, errors }) => {
  await visit(page, '/');
  await expect(page.locator(axesLink)).toHaveAttribute('href', hrefOf('/axes/size/total'));
  expect(errors).toEqual([]);
});
