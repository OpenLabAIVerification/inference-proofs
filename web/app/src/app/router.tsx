/* The routes of the app. Every state a visitor can link to or go Back to is in the address: a path under the base and
   its query. One route per shape of address, its params typed (optional segments `{-$x}`), its query checked by a zod
   schema; each names the view that draws it (staticData.view), so that a change of address inside one
   view updates it and a change to another mounts that one (frame/Frame.tsx).

   Each loader reads the data its view draws from (once: data/load.ts keeps every file it read), writes the address the
   view reads (an unknown section, step, prover... is dropped: a redirect that replaces the entry), and returns the
   view's Meta (title, description, place, way back) beside its data. */
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  type RouterHistory,
  redirect,
} from '@tanstack/react-router';
import { z } from 'zod/mini';
import type { Source } from '../data/load';
import { Frame } from '../frame/Frame';
import * as proversDef from '../views/provers/def';
import { preload } from '../views/registry';
import { canonical, proverMoved } from './addr';
import { board } from './board';
import { defs } from './defs';
import { type Meta, NOTHING_HERE } from './views';

export type RouterContext = { source: Source };

/* the query as the address writes it: every value a string, nothing parsed as JSON */
function parseSearch(s: string): Record<string, string> {
  return Object.fromEntries(new URLSearchParams(s.startsWith('?') ? s.slice(1) : s));
}
function stringifySearch(o: Record<string, unknown>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (typeof v === 'string' && v !== '') q.set(k, v);
  const t = q.toString();
  return t ? `?${t}` : '';
}
const str = z.optional(z.string());
const HomeSearch = z.object({ order: str, open: str });
const BackSearch = z.object({ back: str });
const NotRunSearch = z.object({ s: str });
const LearnSearch = z.object({ prover: str, side: str, open: str, from: str });
const RulesSearch = z.object({ term: str, at: str });

/* the address the visitor asked for, as a path with its query (lower case or not, as typed) */
type Loc = { pathname: string; searchStr: string };
const shown = (l: Loc): string => l.pathname + l.searchStr;

/* the address a view reads differs from the one shown: replace it (the history keeps one entry) */
function written(shown: string, want: string | null): void {
  if (want != null && want !== shown) throw redirect({ href: want, replace: true });
}

/* what every view reads: the board, the site's view, the build's note (each file read once: data/load.ts) */
const shared = async (context: RouterContext) => {
  const [ip, view, note] = await Promise.all([
    context.source.get('ip'),
    context.source.get('view'),
    context.source.get('note'),
  ]);
  return { board: board(ip), view, note };
};

export const rootRoute = createRootRouteWithContext<RouterContext>()({
  /* the path is written in lower case (/P/FlashProve is /p/flashprove); the query keeps its own */
  beforeLoad: ({ location }: { location: Loc }) => {
    if (location.pathname !== location.pathname.toLowerCase()) {
      throw redirect({ href: canonical(location.pathname + location.searchStr), replace: true });
    }
  },
  loader: ({ context }) => shared(context),
  component: Frame,
});

/* ---------------- Provers ---------------- */
const home = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  staticData: { view: 'provers' },
  beforeLoad: () => preload('provers'),
  validateSearch: (s: Record<string, unknown>): z.infer<typeof HomeSearch> => HomeSearch.parse(s),
  loaderDeps: ({ search }) => ({ search }),
  loader: async ({ context, deps: { search }, location }) => {
    const d = await shared(context);
    const p = proversDef.homeParams(d.board, search);
    written(shown(location), proversDef.homeCanon(p));
    return { meta: proversDef.homeMeta(p), p };
  },
});

const axes = createRoute({
  getParentRoute: () => rootRoute,
  path: '/axes/{-$x}/{-$y}',
  staticData: { view: 'provers-axes' },
  beforeLoad: () => preload('provers-axes'),
  loader: async ({ context, params, location }) => {
    await shared(context);
    const p = proversDef.axesParams(params.x, params.y);
    written(shown(location), proversDef.axesCanon(p));
    return { meta: proversDef.axesMeta(p), p };
  },
});

const side = createRoute({
  getParentRoute: () => rootRoute,
  path: '/side/{-$a}/{-$b}',
  staticData: { view: 'provers-side' },
  beforeLoad: () => preload('provers-side'),
  validateSearch: (s: Record<string, unknown>): z.infer<typeof BackSearch> => BackSearch.parse(s),
  loaderDeps: ({ search }) => ({ search }),
  loader: async ({ context, params, deps: { search }, location }) => {
    const d = await shared(context);
    const p = proversDef.sideParams(d.board, params.a, params.b, search.back);
    written(shown(location), proversDef.sideCanon(p));
    return { meta: proversDef.sideMeta(d.board, p), p };
  },
});

const notRun = createRoute({
  getParentRoute: () => rootRoute,
  path: '/not-run/{-$reason}',
  staticData: { view: 'provers-not-run' },
  beforeLoad: () => preload('provers-not-run'),
  validateSearch: (s: Record<string, unknown>): z.infer<typeof NotRunSearch> => NotRunSearch.parse(s),
  loaderDeps: ({ search }) => ({ search }),
  loader: async ({ context, params, deps: { search }, location }) => {
    const d = await shared(context);
    const p = proversDef.notRunParams(d.board, params.reason, search.s);
    written(shown(location), proversDef.notRunCanon(p));
    return { meta: proversDef.notRunMeta(d.board, p), p };
  },
});

const model = createRoute({
  getParentRoute: () => rootRoute,
  path: '/m/{-$id}',
  staticData: { view: 'provers-model' },
  beforeLoad: () => preload('provers-model'),
  loader: async ({ context, params }) => {
    const d = await shared(context);
    const p = { id: params.id ?? '' };
    return { meta: proversDef.modelMeta(d.board, p), p };
  },
});

/* ---------------- a prover's page ---------------- */
const prover = createRoute({
  getParentRoute: () => rootRoute,
  path: '/p/{-$id}/{-$section}/{-$item}',
  staticData: { view: 'prover' },
  beforeLoad: () => preload('prover'),
  validateSearch: (s: Record<string, unknown>): z.infer<typeof BackSearch> => BackSearch.parse(s),
  loaderDeps: ({ search }) => ({ search }),
  loader: async ({ context, params, deps: { search }, location }) => {
    const [d, words, proverDef] = await Promise.all([shared(context), context.source.get('prover'), defs.prover()]);
    const moved = d.board.system(params.id ?? '') ? proverMoved(params.section, params.item) : null;
    if (moved) written(shown(location), `/p/${params.id}/${moved}`);
    const p = proverDef.params(d.board, params, search);
    written(shown(location), proverDef.canon(d.board, p));
    return { meta: proverDef.meta(d.board, p), p, words };
  },
});

/* its deep dive: everything its page rests on, on a page of its own */
const deepDive = createRoute({
  getParentRoute: () => rootRoute,
  path: '/p/$id/deep-dive/{-$part}',
  staticData: { view: 'prover-deep' },
  beforeLoad: () => preload('prover-deep'),
  loader: async ({ context, params, location }) => {
    const [d, words, proverDef] = await Promise.all([shared(context), context.source.get('prover'), defs.prover()]);
    const p = proverDef.deepParams(d.board, params);
    written(shown(location), proverDef.deepCanon(d.board, p));
    return { meta: proverDef.deepMeta(d.board, p), p, words };
  },
});

/* ---------------- Learn ---------------- */
const learn = createRoute({
  getParentRoute: () => rootRoute,
  /* more parts of the path are dropped (Learn reads two) */
  path: '/learn/{-$a}/{-$b}/$',
  staticData: { view: 'learn' },
  beforeLoad: () => preload('learn'),
  validateSearch: (s: Record<string, unknown>): z.infer<typeof LearnSearch> => LearnSearch.parse(s),
  loaderDeps: ({ search }) => ({ search }),
  loader: async ({ context, params, deps: { search }, location }) => {
    const [d, words, proverWords, learnDef] = await Promise.all([
      shared(context),
      context.source.get('learn'),
      context.source.get('prover'),
      defs.learn(),
    ]);
    const p = learnDef.params(d, params, search);
    written(shown(location), learnDef.canon(d, p, search));
    return { meta: learnDef.meta(d, p, search), p, search, words, proverWords };
  },
});

/* ---------------- Who runs it, the glossary ---------------- */
const rulesLoader = async (
  context: RouterContext,
  path: ReadonlyArray<string | undefined>,
  search: { term?: string | undefined; at?: string | undefined },
  shown: string,
) => {
  const [d, rulesDef] = await Promise.all([shared(context), defs.rules()]);
  const p = rulesDef.params(d, path, search);
  written(shown, rulesDef.canon(d, p));
  return { meta: rulesDef.meta(d, p), p };
};
const rulesSearch = (s: Record<string, unknown>): z.infer<typeof RulesSearch> => RulesSearch.parse(s);
const about = createRoute({
  getParentRoute: () => rootRoute,
  path: '/about/{-$a}/$',
  staticData: { view: 'rules' },
  beforeLoad: () => preload('rules'),
  validateSearch: rulesSearch,
  loaderDeps: ({ search }) => ({ search }),
  loader: ({ context, params, deps: { search }, location }) =>
    rulesLoader(context, ['about', params.a], search, shown(location)),
});
const glossary = createRoute({
  getParentRoute: () => rootRoute,
  path: '/glossary/{-$a}/$',
  staticData: { view: 'rules' },
  beforeLoad: () => preload('rules'),
  validateSearch: rulesSearch,
  loaderDeps: ({ search }) => ({ search }),
  loader: ({ context, params, deps: { search }, location }) =>
    rulesLoader(context, ['glossary', params.a], search, shown(location)),
});
const autoresearch = createRoute({
  getParentRoute: () => rootRoute,
  /* more parts of the path are dropped (/autoresearch/x is /autoresearch) */
  path: '/autoresearch/$',
  staticData: { view: 'autoresearch' },
  beforeLoad: () => preload('autoresearch'),
  loader: async ({ context, location }) => {
    const [d, rulesDef] = await Promise.all([shared(context), defs.rules()]);
    written(shown(location), '/autoresearch');
    return { meta: rulesDef.autoresearchMeta(d) };
  },
});

/* ---------------- an address nothing answers ---------------- */
const LOST: Meta = { title: NOTHING_HERE, description: '', place: null, up: '/' };

const lost = createRoute({
  getParentRoute: () => rootRoute,
  path: '$',
  staticData: { view: 'lost' },
  beforeLoad: () => preload('lost'),
  loader: async ({ context }) => {
    await shared(context);
    return { meta: LOST };
  },
});

export const routeTree = rootRoute.addChildren([
  home,
  axes,
  side,
  notRun,
  model,
  prover,
  deepDive,
  learn,
  about,
  glossary,
  autoresearch,
  lost,
]);

export function createAppRouter(o: { history: RouterHistory; source: Source; isServer: boolean; base: string }) {
  return createRouter({
    routeTree,
    history: o.history,
    context: { source: o.source },
    basepath: o.base,
    isServer: o.isServer,
    parseSearch,
    stringifySearch,
    defaultPreload: false,
    /* the frame keeps and puts back the scroll position (app/nav.ts): the router never moves it */
    scrollRestoration: () => false,
    trailingSlash: 'never',
  });
}
export type AppRouter = ReturnType<typeof createAppRouter>;

declare module '@tanstack/react-router' {
  interface Register {
    router: AppRouter;
  }
}
