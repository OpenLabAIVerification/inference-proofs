/* The app on the server, for the prerender only (vite/prerender.ts): the data read from the build's folder, every
   address listed, each drawn to a string. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createMemoryHistory, RouterProvider } from '@tanstack/react-router';
import { renderToString } from 'react-dom/server';
import { board } from './app/board';
import { createAppRouter } from './app/router';
import { words } from './app/words';
import { Card, CardWorld, world } from './card';
import { everyCard, itemsOf } from './card/every';
import { type DataName, held, parse, type Source } from './data/load';
import { widened } from './lib/measure';
import { type Picture, picture, worldOf } from './share/draw';
import * as learnDef from './views/learn/def';
import * as proverDef from './views/prover/def';
import * as proversDef from './views/provers/def';
import * as rulesDef from './views/rules/def';

export { varsCss } from './lib/vars';

const base = import.meta.env.BASE_URL;
export const LOST = '/404';

export function loadData(dir: string): Source {
  const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
  return held({
    ip: read('ip'),
    view: read('view'),
    prover: read('prover'),
    learn: read('learn'),
    note: read('note'),
  });
}

function isSource(x: unknown): x is Source {
  return typeof x === 'object' && x !== null && 'get' in x;
}

/* every address of the app, as the views write them; the prerender writes each as its own page */
export async function addresses(data: unknown): Promise<string[]> {
  if (!isSource(data)) throw new Error('addresses needs the data loadData read');
  const [ip, view, note] = await Promise.all([data.get('ip'), data.get('view'), data.get('note')]);
  const d = { board: board(ip), view, note };
  return [
    ...proversDef.addresses(d.board),
    ...proverDef.addresses(d.board),
    ...learnDef.addresses(d),
    ...rulesDef.addresses(d),
  ];
}

/* the share picture of each prover, drawn once a build (share/draw.tsx) */
const drawn = new WeakMap<Source, Promise<ReadonlyMap<string, Picture>>>();
function pictures(data: Source): Promise<ReadonlyMap<string, Picture>> {
  let p = drawn.get(data);
  if (!p) {
    p = Promise.all([data.get('ip'), data.get('view'), data.get('note')]).then(([ip, view, note]) => {
      const b = board(ip);
      const w = worldOf(b, view, note);
      return new Map(b.systems.map((s) => [s.id, picture(w, s)]));
    });
    drawn.set(data, p);
  }
  return p;
}

type Share = { file: string; alt: string; stamp: string };

export async function render(
  address: string,
  data: unknown,
): Promise<{ html: string; title: string; description: string; share: Share | null }> {
  if (!isSource(data)) throw new Error('render needs the data loadData read');
  const history = createMemoryHistory({ initialEntries: [`${base}${address.replace(/^\//, '')}`] });
  const router = createAppRouter({ history, source: data, isServer: true, base });
  await router.load();
  const html = renderToString(<RouterProvider router={router} />);
  const leaf = router.state.matches[router.state.matches.length - 1];
  const loaded: unknown = leaf?.loaderData;
  const meta = loaded && typeof loaded === 'object' && 'meta' in loaded ? loaded.meta : null;
  const title = meta && typeof meta === 'object' && 'title' in meta && typeof meta.title === 'string' ? meta.title : '';
  const description =
    meta && typeof meta === 'object' && 'description' in meta && typeof meta.description === 'string'
      ? meta.description
      : '';
  const at = router.state.location.pathname + router.state.location.searchStr;
  if (at !== address) throw new Error(`${address} is written ${at} by the app`);
  /* a prover's page and its deep dive, at every address of them, name the prover's own share picture */
  const params: Record<string, unknown> = leaf?.params ?? {};
  const view = leaf?.staticData.view;
  const own =
    view === 'prover' || view === 'prover-deep' ? (await pictures(data)).get(String(params['id'])) : undefined;
  const share = own ? { file: own.file, alt: own.alt, stamp: own.stamp } : null;
  return { html, title: `${title ? `${title}, ` : ''}Inference Proofs`, description, share };
}

/* Every card of the board at every size and side, drawn as it is and drawn with the type set a little wider
   (lib/measure.ts widened): the cards whose words or line breaks would change where an engine's canvas sets the faces
   wider than the table. A page carries one choice for every engine: the prerender stops on any. The markup is compared
   without its classes (a fitted size is a class of vars.css). */
export async function unstable(data: unknown): Promise<string[]> {
  if (!isSource(data)) throw new Error('unstable needs the data loadData read');
  const [ip, view, note] = await Promise.all([data.get('ip'), data.get('view'), data.get('note')]);
  const b = board(ip);
  const cards = everyCard(itemsOf(b));
  const draw = (): string[] => {
    const w = world({ ip: b.ip, view, note, words });
    return cards.map((c) =>
      renderToString(
        <CardWorld value={w}>
          <Card {...c.props} />
        </CardWorld>,
      ).replace(/ class="[^"]*"/g, ''),
    );
  };
  const at = draw();
  const wide = widened(draw);
  return cards.filter((_, k) => at[k] !== wide[k]).map((c) => c.name);
}
