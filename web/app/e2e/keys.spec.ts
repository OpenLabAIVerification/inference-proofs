/* The keyboard reaches every control, and the keys the app documents do what they say.
   Tab: on each kind of screen, at 1440 by 900 and 390 by 844, every visible, enabled control (a link, a button, a field,
   a fold's summary, an element in the tab order) is reached by Tab from the top of the page, and each control focused is
   in the window once it has the focus.
   Keys (js/core.js, the views' App.keys): "/" and Cmd or Ctrl K open the finder, Esc closes it, 1 2 3 go to the three
   places; each view's own keys, checked by what they change on screen. */
import type { Page } from '@playwright/test';
import { at, expect, heading, settled, test, visit } from './site';

/* one screen of each kind */
const SCREENS: [string, string][] = [
  ['home', '/'],
  ['home, a hand open', '/?open=llama-4-maverick'],
  ['axes', '/axes/size/total'],
  ['side by side, empty', '/side'],
  ['side by side, two', '/side/flashprove/sash'],
  ['not run', '/not-run'],
  ['not run, a reason', '/not-run/licence'],
  ['not run, a card drawn', '/not-run/licence?s=ezkl'],
  ['model', '/m/llama-4-maverick'],
  ['prover', '/p/flashprove'],
  ['prover, a section', '/p/sash/checks'],
  ['learn hub', '/learn'],
  ['learn step', '/learn/proving?prover=flashprove'],
  ['learn, the last step', '/learn/card?prover=sash'],
  ['article', '/learn/read/method'],
  ['rules', '/rules'],
  ['rules section', '/rules/checks'],
  ['rules item', '/rules/criteria/unforgeable'],
  ['about', '/about'],
  ['glossary', '/glossary'],
  ['glossary term', '/glossary/commitment'],
  ['autoresearch', '/autoresearch'],
  ['lost', '/nothing-here'],
];

const SIZES = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'phone', width: 390, height: 844 },
] as const;

/* every control a reader can see and use, numbered on the page (data-e2e-tab); their names */
async function controls(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const sel = 'a[href], button, input, select, textarea, summary, [tabindex="0"]';
    const name = (e: Element): string =>
      `${e.tagName.toLowerCase()}${e.id ? `#${e.id}` : ''}${typeof e.className === 'string' && e.className ? `.${e.className.trim().split(/\s+/).slice(0, 2).join('.')}` : ''} "${(e.textContent || e.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30)}"`;
    const seen = (e: Element): boolean => {
      if (e.closest('[hidden], [inert], [aria-hidden="true"]')) return false;
      for (let n: Element | null = e; n; n = n.parentElement) {
        /* inside a closed fold: only its own summary is shown */
        if (n instanceof HTMLDetailsElement && n !== e && !n.open && e.closest('summary')?.parentElement !== n)
          return false;
        const cs = getComputedStyle(n);
        if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
      }
      const r = e.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const out: string[] = [];
    for (const e of document.querySelectorAll(sel)) {
      e.removeAttribute('data-e2e-tab');
      if (!(e instanceof HTMLElement)) continue;
      if (e.tabIndex < 0 || ('disabled' in e && e.disabled === true) || !seen(e)) continue;
      /* a summary is the control of its details, a details' first summary only */
      e.setAttribute('data-e2e-tab', String(out.length));
      out.push(name(e));
    }
    return out;
  });
}

/* Tab from the top of the page until the focus comes round to the first control again: the numbers of the controls
   reached, and the ones focused out of the window. WebKit, like Safari, tabs to links and buttons with Option. */
async function walk(page: Page, key: string, max: number): Promise<{ reached: Set<number>; unseen: string[] }> {
  const reached = new Set<number>(),
    unseen: string[] = [];
  /* the start of the sequence: a point before everything on the page, in no tab order of its own */
  await page.evaluate(() => {
    const s = document.createElement('span');
    s.id = 'e2e-start';
    s.tabIndex = -1;
    document.body.prepend(s);
    s.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  });
  let first: string | null = null;
  for (let i = 0; i < max; i++) {
    await page.keyboard.press(key);
    const f = await page.evaluate(() => {
      const a = document.activeElement;
      if (!a || a === document.body || a.id === 'e2e-start') return null;
      const r = a.getBoundingClientRect();
      const inView =
        r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
      return {
        n: a.getAttribute('data-e2e-tab'),
        id: `${a.tagName}:${a.getAttribute('data-e2e-tab') ?? a.outerHTML.slice(0, 80)}`,
        inView,
        name: `${a.tagName.toLowerCase()} "${(a.textContent || a.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30)}"`,
      };
    });
    if (f === null) continue;
    if (first === null) first = f.id;
    else if (f.id === first) break;
    if (f.n !== null) reached.add(Number(f.n));
    if (!f.inView) unseen.push(f.name);
  }
  return { reached, unseen };
}

test.describe('Tab reaches every control', () => {
  for (const size of SIZES) {
    test.describe(size.name, () => {
      test.use({ viewport: { width: size.width, height: size.height } });
      for (const [kind, address] of SCREENS) {
        test(`${kind} (${address})`, async ({ page, errors, browserName }) => {
          await visit(page, address);
          const names = await controls(page);
          expect(names.length).toBeGreaterThan(0);
          const key = browserName === 'webkit' ? 'Alt+Tab' : 'Tab';
          const { reached, unseen } = await walk(page, key, names.length * 2 + 40);
          const missed = names.filter((_, i) => !reached.has(i));
          expect(missed, `${browserName}: controls Tab does not reach`).toEqual([]);
          expect(unseen, 'controls focused out of the window').toEqual([]);
          expect(errors).toEqual([]);
        });
      }
    });
  }
});

/* a key pressed with the focus on the page, not in a field */
async function press(page: Page, key: string, ms = 400): Promise<void> {
  await page.keyboard.press(key);
  await page.waitForTimeout(ms);
}

test.describe('the keys of the frame', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('"/" opens the finder, Esc closes it', async ({ page, errors }) => {
    await visit(page, '/rules');
    await press(page, '/');
    await expect(page.locator('#finder')).toBeVisible();
    await expect(page.locator('#find-in')).toBeFocused();
    await expect(page.locator('#find-in')).toHaveAttribute('aria-expanded', 'true');
    /* the key that opened it is not typed into the field */
    await expect(page.locator('#find-in')).toHaveValue('');
    await press(page, 'Escape');
    await expect(page.locator('#finder')).toBeHidden();
    await expect(page.locator('#find-in')).toHaveAttribute('aria-expanded', 'false');
    expect(at(page)).toBe('/rules');
    expect(errors).toEqual([]);
  });

  for (const mod of ['Meta', 'Control']) {
    test(`${mod}+K opens the finder`, async ({ page, errors }) => {
      await visit(page, '/learn');
      await press(page, `${mod}+k`);
      await expect(page.locator('#finder')).toBeVisible();
      await expect(page.locator('#find-in')).toBeFocused();
      await press(page, 'Escape');
      await expect(page.locator('#finder')).toBeHidden();
      expect(at(page)).toBe('/learn');
      expect(errors).toEqual([]);
    });
  }

  test('typed in the finder, a word finds its entry; Enter opens it; arrows move the choice', async ({
    page,
    errors,
  }) => {
    await visit(page, '/');
    await press(page, '/');
    await page.keyboard.type('sash');
    await expect(page.locator('#find-list [role=option][aria-selected=true]')).toHaveCount(1);
    const firstId = await page.locator('#find-in').getAttribute('aria-activedescendant');
    await press(page, 'ArrowDown', 100);
    expect(await page.locator('#find-in').getAttribute('aria-activedescendant')).not.toBe(firstId);
    await press(page, 'ArrowUp', 100);
    expect(await page.locator('#find-in').getAttribute('aria-activedescendant')).toBe(firstId);
    await press(page, 'Enter');
    await expect.poll(() => at(page)).toBe('/p/sash');
    await expect(page.locator('#finder')).toBeHidden();
    expect(errors).toEqual([]);
  });

  test('1, 2 and 3 go to the three places', async ({ page, errors }) => {
    await visit(page, '/autoresearch');
    await press(page, '2');
    await expect.poll(() => at(page)).toBe('/learn');
    await settled(page, 300);
    await press(page, '3');
    await expect.poll(() => at(page)).toBe('/rules');
    await settled(page, 300);
    await press(page, '1');
    await expect.poll(() => at(page)).toBe('/');
    await expect(page.locator('#bar [aria-current="page"]')).toHaveCount(1);
    expect(errors).toEqual([]);
  });

  test('a key typed in the finder field is not a key of the page', async ({ page, errors }) => {
    await visit(page, '/');
    await press(page, '/');
    await page.keyboard.type('2');
    expect(at(page)).toBe('/');
    await expect(page.locator('#find-in')).toHaveValue('2');
    expect(errors).toEqual([]);
  });
});

test.describe('the keys of the views', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('home: Esc puts a hand away', async ({ page, errors }) => {
    await visit(page, '/?open=llama-4-maverick');
    await press(page, 'Escape');
    await expect.poll(() => at(page)).toBe('/');
    expect(errors).toEqual([]);
  });

  test('prover: f turns the card over and back, in the address', async ({ page, errors }) => {
    await visit(page, '/p/flashprove');
    const turn = page.locator('#stage [data-turn]');
    await expect(turn).toHaveAttribute('aria-pressed', 'false');
    await press(page, 'f', 700);
    await expect(turn).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#stage .ipc[data-size="hand"]').first()).toHaveAttribute('data-side', 'back');
    expect(at(page)).toBe('/p/flashprove?back=1');
    await press(page, 'f', 700);
    await expect(turn).toHaveAttribute('aria-pressed', 'false');
    expect(at(page)).toBe('/p/flashprove');
    expect(errors).toEqual([]);
  });

  test('prover: the arrows step to the next prover on the same model (none here)', async ({ page, errors }) => {
    await visit(page, '/p/sash');
    await press(page, 'ArrowRight');
    expect(at(page)).toBe('/p/sash');
    await press(page, 'ArrowLeft');
    expect(at(page)).toBe('/p/sash');
    expect(errors).toEqual([]);
  });

  test('side by side: f turns both cards', async ({ page, errors }) => {
    await visit(page, '/side/flashprove/sash');
    await press(page, 'f', 700);
    expect(at(page)).toBe('/side/flashprove/sash?back=1');
    await press(page, 'f', 700);
    expect(at(page)).toBe('/side/flashprove/sash');
    expect(errors).toEqual([]);
  });

  test('not run: the arrows step through the drawn deck, f turns the card, Esc puts it back', async ({
    page,
    errors,
  }) => {
    await visit(page, '/not-run/licence?s=ezkl');
    await press(page, 'ArrowRight');
    await expect.poll(() => at(page)).toBe('/not-run/licence?s=jstprove');
    await press(page, 'ArrowLeft');
    await expect.poll(() => at(page)).toBe('/not-run/licence?s=ezkl');
    const held = page.locator('#stage .ipc-notrun:not([data-size="mini"])').first();
    const side = await held.getAttribute('data-side');
    await press(page, 'f', 700);
    expect(await held.getAttribute('data-side')).not.toBe(side);
    await press(page, 'Escape');
    await expect.poll(() => at(page)).toBe('/not-run/licence');
    expect(errors).toEqual([]);
  });

  test('model: the arrows step to the next model, f turns its card', async ({ page, errors }) => {
    await visit(page, '/m/llama-4-maverick');
    const h1 = await heading(page);
    await press(page, 'ArrowRight');
    await expect.poll(() => at(page)).toBe('/m/llama-3.1-8b');
    expect(await heading(page)).not.toBe(h1);
    await press(page, 'ArrowLeft');
    await expect.poll(() => at(page)).toBe('/m/llama-4-maverick');
    const turn = page.locator('#stage .provers-mturn');
    await expect(turn).toHaveAttribute('aria-pressed', 'false');
    await press(page, 'f', 700);
    await expect(turn).toHaveAttribute('aria-pressed', 'true');
    expect(errors).toEqual([]);
  });

  test('learn: the arrows step, Shift the chapters, Home and End the ends, f turns the card', async ({
    page,
    errors,
  }) => {
    await visit(page, '/learn/serving?prover=flashprove');
    await press(page, 'ArrowRight');
    await expect.poll(() => at(page)).toBe('/learn/statement?prover=flashprove');
    await press(page, 'ArrowLeft');
    await expect.poll(() => at(page)).toBe('/learn/serving?prover=flashprove');
    await press(page, 'Shift+ArrowRight');
    await expect.poll(() => at(page)).toBe('/learn/proving?prover=flashprove');
    await press(page, 'Shift+ArrowLeft');
    await expect.poll(() => at(page)).toBe('/learn/request?prover=flashprove');
    await press(page, 'End');
    await expect.poll(() => at(page)).toBe('/learn/card?prover=flashprove');
    await press(page, 'Home');
    await expect.poll(() => at(page)).toBe('/learn/request?prover=flashprove');
    await press(page, 'f', 700);
    await expect.poll(() => at(page)).toBe('/learn/request?prover=flashprove&side=back');
    expect(errors).toEqual([]);
  });

  test('learn: on the hub, the right arrow starts the steps', async ({ page, errors }) => {
    await visit(page, '/learn?prover=sash');
    await press(page, 'ArrowRight');
    await expect.poll(() => at(page)).toBe('/learn/request?prover=sash');
    expect(errors).toEqual([]);
  });

  test('learn: on the last step, the up and down arrows walk the lines of the card', async ({ page, errors }) => {
    await visit(page, '/learn/card?prover=flashprove');
    await press(page, 'ArrowDown');
    const a = await page.evaluate(() => document.activeElement?.textContent ?? '');
    await press(page, 'ArrowDown');
    const b = await page.evaluate(() => document.activeElement?.textContent ?? '');
    expect(b).not.toBe(a);
    await press(page, 'ArrowUp');
    expect(await page.evaluate(() => document.activeElement?.textContent ?? '')).toBe(a);
    expect(at(page)).toBe('/learn/card?prover=flashprove');
    expect(errors).toEqual([]);
  });

  test('rules: the arrows walk the names of the rules', async ({ page, errors }) => {
    await visit(page, '/rules/checks');
    const names = page.locator('#stage .rules-nm h2 a');
    await names.first().focus();
    await press(page, 'ArrowDown', 100);
    await expect(names.nth(1)).toBeFocused();
    await press(page, 'ArrowUp', 100);
    await expect(names.first()).toBeFocused();
    expect(errors).toEqual([]);
  });

  test('who runs it: Esc closes a term opened in place, then goes up', async ({ page, errors }) => {
    await visit(page, '/about?term=pinned-commit');
    await expect(page.locator('#stage .rules-def')).toHaveCount(1);
    await press(page, 'Escape');
    await expect.poll(() => at(page)).toBe('/about');
    await expect(page.locator('#stage .rules-def')).toHaveCount(0);
    await press(page, 'Escape');
    await expect.poll(() => at(page)).toBe('/');
    expect(errors).toEqual([]);
  });

  test('autoresearch: Esc closes a term opened in place, then goes up', async ({ page, errors }) => {
    await visit(page, '/autoresearch');
    const term = page.locator('#stage a.term[data-term]').first();
    await term.click();
    await expect(page.locator('#stage .rules-def')).toHaveCount(1);
    await expect(term).toHaveAttribute('aria-expanded', 'true');
    await press(page, 'Escape');
    await expect(page.locator('#stage .rules-def')).toHaveCount(0);
    await expect(term).toBeFocused();
    expect(at(page)).toBe('/autoresearch');
    await press(page, 'Escape');
    await expect.poll(() => at(page)).toBe('/');
    expect(errors).toEqual([]);
  });
});
