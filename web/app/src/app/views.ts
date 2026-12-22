/* What the frame knows of a view, whatever draws it. A route's loader returns its view's `Meta` beside the data the view
   draws from; the frame reads the leaf route's (frame/meta.ts) to light the bar, title the page, and know the way
   back. A view is defined by its routes (app/router.tsx) and its def module (views/<family>/def.ts). */

/* Compare's first address: the plot of proving cost by model size (views/provers/def.ts axesCanon writes it the same) */
export const COMPARE_HREF = '/axes/size/proving';

/* the one thing of the bar that is lit: a place, Who runs it ('about', no place lit), or nothing */
export type Place = 'provers' | 'compare' | 'learn' | 'about' | null;

/* the views; a change of address inside one view updates it, a change to another mounts that one */
export type ViewName =
  | 'provers'
  | 'provers-axes'
  | 'provers-side'
  | 'provers-not-run'
  | 'provers-model'
  | 'prover'
  | 'prover-deep'
  | 'learn'
  | 'rules'
  | 'autoresearch'
  | 'lost';

export type Meta = {
  /* document.title is `${title}, Inference Proofs`, or the site's name alone when it is '' */
  title: string;
  /* the page's description (prerendered <meta name="description">), a sentence of the data */
  description: string;
  place: Place;
  /* where Esc and the way back lead, or null for the home's own */
  up: string | null;
};

/* the h1 and the title of the page of nothing at an address */
export const NOTHING_HERE = 'Page not found';

const NO_META: Meta = { title: '', description: '', place: null, up: null };
const PLACES: ReadonlyArray<Place> = ['provers', 'compare', 'learn', 'about', null];
const isPlace = (x: unknown): x is Place => PLACES.some((p) => p === x);

/* the Meta a route's loader returned beside its data, or none */
export function metaOf(data: unknown): Meta {
  if (!data || typeof data !== 'object' || !('meta' in data)) return NO_META;
  const m = data.meta;
  if (!m || typeof m !== 'object' || !('title' in m && 'place' in m && 'up' in m && 'description' in m)) return NO_META;
  const { title, place, up, description } = m;
  if (typeof title !== 'string' || typeof description !== 'string' || !(up === null || typeof up === 'string'))
    return NO_META;
  return isPlace(place) ? { title, description, place, up } : NO_META;
}

/* an entry of the finder: a view's finder() gives a list of them */
export type FinderEntry = {
  label: string;
  /* the group it is listed under: 'prover' | 'prover page' | 'model' | 'check' | 'criterion' | 'rule' | 'learn' | 'term'
     | 'not run' | 'place', or a view's own */
  kind: string;
  href: string;
  sub?: string;
  keys?: string;
  card?: { kind: 'prover' | 'model'; id: string };
};

declare module '@tanstack/router-core' {
  interface StaticDataRouteOption {
    view?: ViewName;
  }
}
