# The site

This folder holds the public site for www.inferenceproofs.ai: one application, `app/`, prerendered to static pages and served at `/`. What it prints follows [`STANDARD.md`](../STANDARD.md) §12; where it prints each line follows [`DEPTH.md`](DEPTH.md).

## How it is made

```
harness (records, board, claim cards, level file)  +  content/ (the authored words)
   └─ iproofs site data  ->  app/data/*.json   (committed: the host does not run Python)
app/ (Vite)              ->  every address prerendered  ->  app/dist/, served by Vercel
```

- **Data.** `uv run iproofs site data --board PATH [--out DIR] [--note preview|none]` writes `app/data/` from the board file given, which must be a `board/2` file. `iproofs.site` computes one view (`view.py`, `system.py`, `inputs.py`) and writes it with the canonical writers (STANDARD.md §12): `view.json` the view whole, `ip.json` what a card prints (`cards.py`: every figure is a value the board stores, copied with its unit, n and range, or null with its reason), `learn.json` the sentences of Learn's steps (`learn.py`, from `content/checks.yaml`), `prover.json` the sentences of a prover's page (the criteria package), and `note.json` what the data is when it is not a release's. No figure is typed or computed for display: `app/src/lib/format.ts` formats what the data holds. The cards print the figures of §4.2, cost in held GPU-seconds; a board of another schema stops the command with a config error.
- **The committed data** is `preview/build.py`'s: it builds the board on the development sessions in `preview/` in a copy of the tree and writes `app/data/` from it. To refresh it: `uv run python preview/build.py OUT`.
- **Content.** `content/` holds every authored word the site prints: the Learn articles (`*.md`, in the Markdown subset of `app/src/views/learn/marks.ts`), `index.yaml` (the hub, the tracks, the glossary), `glossary.md`, `about.yaml` (About: who runs it, ties, disclosures, the level, corrections; each row's text in the same Markdown), `autoresearch-mock.yaml`, `names.yaml` (check and criterion names, questions, grade, null-reason and scope words), `checks.yaml` (the checks' sentences and rules) and `prover.yaml` (the fixed notes of Cost and Fidelity). A `{slot}` in a sentence is filled by the harness from the records or the level file; a slot left unfilled stops the build.
- **Other inputs** of the harness: `levels/L1.yaml`, the board file, the claim cards `systems/<system>/claim.yaml`, and `content/facts.json` (schema `site-facts/1`: display names, licences, the credit and its partners, each unrun system's reason under §1.4).

## The application (`app/`)

The provers by model, each as a card (cost vs serving and the proving multiple, proof size, time to check, the five criteria, and on its back the six checks and the one-time work in GPU-seconds; its figures to two significant digits save the multiples, a criterion's row a link to that criterion), Compare (the plot of two figures and two systems side by side), a prover's page at depth, Learn as one request followed step by step, About, the glossary and Autoresearch.

**Stack.** TypeScript 5 (strict, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`), React 19, Vite, TanStack Router (real paths from `/`), zod (`zod/mini`) at the data boundary only, Zustand for the little state that is not in the address, react-spring for every move, Tailwind 4 (the tokens in `@theme`, `src/styles/app.css`), Vitest, Playwright and Biome. The dependencies are locked in `package-lock.json` and installed by `npm ci`.

**Layout.** `src/` the app: `app/` (addresses, the history rules, the route table, the store), `frame/` (the bar, the foot, the finder, the moves between screens), `card/` (the card, its flight), `views/<view>/` (each view: `def.ts` says what it reads of its address, its title and its way back, and lists its addresses for the prerender), `data/` (one zod schema a data file), `lib/` (the one formatting module, the faces' metrics, the class of a continuous value), `share/` (the provers' share pictures), `styles/`. `vite/` the build's plugin and the prerender. `public/` what is served as is (fonts and `fonts/faces.css`, icons, the share pictures under `og/`, the partners' marks under `members/`, `robots.txt`). `e2e/` the browser suite. `data/` the data files.

**The prerender** (`vite/prerender.ts`) writes `<address>/index.html` for every address the views list, `404.html`, `sitemap.xml` and `llms.txt`, and gives each page its canonical address and share-card tags (`CARDS_SITE`, by default `https://www.inferenceproofs.ai`). It stops if a redirect of `vercel.json` leads to an address it did not write. A value that varies continuously (a fitted size, a place on a chart, a model's ink) is a class whose rule is in `vars.css` (`src/lib/vars.ts`), so no element carries a `style` attribute. Text is sized from a table of the faces' advances and kerning (`src/lib/metrics.json`), the same on the server and in the browser. With scripts off a page reads as its path.

**The share pictures.** Every address of a prover's page names the prover's own picture, `public/og/p/<id>.png` (2400 by 1260): the front of its card cut wide, drawn by `src/share/` from the card's own model, so it prints the card's words and figures. Every other page names `og/home.png`. The pictures are committed, as the host builds with no browser: `npm run cards:og` paints, with Chrome, each picture that is not drawn from the data as it is, and removes one no prover has. A picture carries the hash of the document it was painted from; `cards:unit` fails on a picture that is missing or stale, and the build names `og/home.png` on the page of a prover whose picture is, so no page shows a picture of other figures.

## Build and check

From `web/`, after `npm ci`:

```
npm run cards:build           # app/dist: every address prerendered, the data beside it
npm run cards:dev             # a dev server at http://127.0.0.1:4440/
npm run cards:types && npm run cards:lint && npm run cards:unit
npm run cards:og              # the provers' share pictures, after the data or their design changed (Chrome)
CARDS_TARGET=new npx playwright test --config app/playwright.config.ts   # the browser suite against app/dist
```

To look at the built site: `python3 -I -m http.server 4440 --bind 127.0.0.1 --directory app/dist`, then http://127.0.0.1:4440/.

## Deploy

Vercel builds from git with Root Directory `web`: `buildCommand` runs `npm ci` and `npm run cards:build`, and serves `app/dist`. `vercel.json` is kept by hand: one Content-Security-Policy for every path (scripts and styles from the site's own files only, the drawn icons of its stylesheets as `data:` images), a year's cache for `/assets/` and `/fonts/`, and a permanent redirect from every address of the earlier site to its place (`/sash` to `/p/sash`, `/mandate` to `/about`, `/overview` to `/axes/size/total`, `/app/*` to `/*`, and so on). A deployment builds only when `web/` changed (`ignoreCommand`).

## Design

Content placement is governed by depth: the surface shows results, and each step down reveals more about how they were produced. [`DEPTH.md`](DEPTH.md) holds the depth map, the placement test and the owner's decisions; it places lines and never decides what is measured (STANDARD.md §12). Read it before adding anything to a page.

The wordmark is set as a formal expression, INFERENCE ⊢ PROOFS, in uppercase Big Shoulders Display with the turnstile between the two words at cap height. The turnstile mark ⊢ is constructed on a 20 × 15 unit grid (1 unit = cap height / 15): a solid 3-unit stem with three 5-unit square cells along its centre line separated by 1-unit gaps, the first cell joined to the stem.

The visual system is "an instrument, made of words": a site built to be operated rather than skimmed. Its palette takes Lucid Computing's colours: a night ground (`#07080c`), white text, muted text, rules and hairlines, a lift ground for active rows, and one accent blue reserved for the benchmark's own chrome (never data values or states). The tokens live in `app/src/styles/app.css`. No block carries a bar of colour along one of its sides (no card, box, quote, note or row of a list), and no card an edge of stock drawn under or beside it: a block is set apart by its ground, a full outline, a hairline between cells or a square mark. `app/src/styles/edge.test.ts` fails on a side border wider than a hairline, a shadow inside one side only and a hard shadow moved off its box.
