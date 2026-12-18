/* Reference screenshots: one screen of each kind, and a few states (the finder open, empty and with a word typed; a
   card turned to its back; a fold and a criterion opened on a prover's page; the lost page), at 390 by 844, 1024 by 768
   and 1440 by 900; a long page also whole, at 1440 by 900. A shot is named by its kind and its size, never by the form of
   its address: the same names hold for the rewrite.
   Make the references with CARDS_TARGET=old and --update-snapshots; they live in e2e/.refs/<browser>/ (not committed). */
import type { Page } from '@playwright/test';
import { looksAsReference } from './looks';
import { expect, SIZES, settled, test, visit } from './site';

interface Shot {
  name: string;
  address: string;
  /* what is done once the screen has settled */
  act?: (page: Page) => Promise<void>;
  /* a long page: also one capture of the whole page at 1440 by 900 */
  whole?: boolean;
  /* what is left out of the capture (drawn unseen, in its place): an address as the page prints it, which the two forms
     of address write apart ('#/p/nobody', '/p/nobody'), and whose width follows its text; what the old app printed
     wrong and the new one prints otherwise */
  hide?: string;
}

const finder = (text: string) => async (page: Page) => {
  await page.keyboard.press('/');
  if (text) await page.keyboard.type(text);
  await page.waitForTimeout(400);
};

const SHOTS: Shot[] = [
  { name: 'home', address: '/', whole: true },
  { name: 'home-hand-open', address: '/?open=llama-4-maverick', whole: true },
  { name: 'home-by-proof-size', address: '/?order=size' },
  { name: 'axes', address: '/axes/size/total', whole: true },
  { name: 'axes-fidelity-by-check-time', address: '/axes/verify/fidelity' },
  { name: 'side-empty', address: '/side' },
  { name: 'side-one', address: '/side/flashprove' },
  { name: 'side-two', address: '/side/flashprove/sash', whole: true },
  { name: 'side-two-back', address: '/side/flashprove/sash?back=1' },
  { name: 'not-run', address: '/not-run', whole: true },
  { name: 'not-run-reason', address: '/not-run/licence' },
  { name: 'not-run-card', address: '/not-run/licence?s=ezkl' },
  { name: 'model', address: '/m/llama-4-maverick', whole: true },
  { name: 'model-empty', address: '/m/gpt-2' },
  /* a prover's rail: the old app's held the tabs alone, the new one is led by the way back to Provers (prover.spec.ts
     holds it) */
  { name: 'prover', address: '/p/flashprove', whole: true, hide: '.prover-rail' },
  { name: 'prover-back', address: '/p/flashprove?back=1', hide: '.prover-rail' },
  { name: 'prover-section', address: '/p/sash/cost', hide: '.prover-rail' },
  { name: 'prover-fold-open', address: '/p/flashprove/statement/claim-card', hide: '.prover-rail' },
  { name: 'prover-criterion-open', address: '/p/flashprove/criteria/integrity', hide: '.prover-rail' },
  { name: 'learn-hub', address: '/learn', whole: true },
  { name: 'learn-step', address: '/learn/proving?prover=flashprove', whole: true },
  { name: 'learn-step-check', address: '/learn/model-check?prover=sash' },
  /* the foot beside the small card: the old app ran "our reading" into the grade ("our readingPartly met") */
  { name: 'learn-step-rule-open', address: '/learn/integrity?prover=flashprove&open=rule', hide: '.learn-slot' },
  { name: 'learn-last-step', address: '/learn/card?prover=sash' },
  { name: 'article', address: '/learn/read/method', whole: true },
  { name: 'rules', address: '/rules', whole: true },
  { name: 'rules-section', address: '/rules/checks', whole: true },
  { name: 'rules-item', address: '/rules/criteria/unforgeable' },
  { name: 'about', address: '/about', whole: true },
  { name: 'about-term-open', address: '/about?term=pinned-commit' },
  { name: 'glossary', address: '/glossary' },
  { name: 'glossary-letter', address: '/glossary?at=S' },
  { name: 'glossary-term', address: '/glossary/commitment' },
  { name: 'autoresearch', address: '/autoresearch', whole: true },
  { name: 'lost', address: '/nothing-here', hide: '.lost .data' },
  { name: 'lost-prover', address: '/p/nobody', hide: '.lost .data' },
  { name: 'finder-empty', address: '/', act: finder('') },
  { name: 'finder-typed', address: '/', act: finder('sash') },
  { name: 'finder-nothing-found', address: '/', act: finder('qqqq') },
];

/* the page as it rests: the faces in, what plays on arrival over, nothing hovered or focused by the mouse */
async function still(page: Page): Promise<void> {
  await settled(page, 1200);
  await page.evaluate(() => document.fonts.ready);
  /* a screen that lands on a part of the page (a reason, a section) lands at an offset measured on a fractional layout:
     WebKit puts it one pixel apart from one run to the next. The offset is taken down to an even pixel. */
  await page.evaluate(() => {
    const y = Math.round(window.scrollY);
    if (y % 2 === 1) window.scrollTo(0, y - 1);
  });
  await page.waitForTimeout(100);
}

/* a long page brought whole into its resting state: what arrives as it scrolls into view has arrived, and the page is
   back at its top */
async function throughout(page: Page): Promise<void> {
  await page.evaluate(async () => {
    const step = Math.max(200, innerHeight - 100);
    for (let y = 0; y < document.documentElement.scrollHeight; y += step) {
      window.scrollTo(0, y);
      await new Promise((r) => setTimeout(r, 60));
    }
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(800);
}

for (const size of SIZES) {
  test.describe(`shots at ${size.width} by ${size.height}`, () => {
    test.use({ viewport: { width: size.width, height: size.height } });
    for (const shot of SHOTS) {
      test(shot.name, { tag: '@shot' }, async ({ page, errors }) => {
        await visit(page, shot.address);
        await still(page);
        if (shot.act) await shot.act(page);
        const style = shot.hide ? `${shot.hide} { visibility: hidden !important; }` : undefined;
        await looksAsReference(page, `${shot.name}-${size.name}.png`, { style });
        if (shot.whole && size.name === 'desktop') {
          await throughout(page);
          await looksAsReference(page, `${shot.name}-${size.name}-whole.png`, { fullPage: true, style });
        }
        expect(errors).toEqual([]);
      });
    }
  });
}
