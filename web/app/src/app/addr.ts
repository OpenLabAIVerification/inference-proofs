/* Addresses. An address is a path under the base, with its query: '/p/flashprove/cost', '/learn/proof?prover=sash',
   '/' for the home. These builders are the only place one is written . The path
   is always written in lower case; the query keeps its own. */

export type Query = Readonly<Record<string, string | number | null | undefined>>;

export const slug = (t: string | null | undefined): string =>
  String(t ?? '')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9.]+/g, '-')
    .replace(/^-+|-+$/g, '');

function part(x: string): string {
  return encodeURIComponent(x).replace(/%2C/gi, ',');
}

/* href(['p', 'flashprove', 'cost']), href('learn/proof', {prover: 'sash'}) */
export function href(
  path: ReadonlyArray<string | number | null | undefined> | string,
  query?: Query | URLSearchParams,
): string {
  const parts = (typeof path === 'string' ? path.replace(/^\/+/, '').split('/') : path)
    .filter((x): x is string | number => x != null && x !== '')
    .map((x) => part(String(x)));
  const q = new URLSearchParams(query instanceof URLSearchParams ? query : undefined);
  if (query && !(query instanceof URLSearchParams)) {
    for (const [k, v] of Object.entries(query)) if (v != null && v !== '') q.set(k, String(v));
  }
  const s = q.toString();
  return `/${parts.join('/')}${s ? `?${s}` : ''}`;
}

/* the deep dive of a prover, whole or at one of its parts */
export const deepDive = (id: string, part?: string | null): string => href(['p', id, 'deep-dive', part]);
/* the places of a prover's page that had a section, or a fold, of another name until 2026-12-22, and where each stands
   now, after /p/<id>/. The site's words and older links still name them (web/vercel.json redirects the addresses). */
const PROVER_MOVED: Readonly<Record<string, string>> = {
  statement: 'deep-dive/statement',
  checks: 'runs',
  'checks/records': 'deep-dive/checks',
  fidelity: 'criteria/fidelity',
  'fidelity/copies': 'deep-dive/fidelity',
  sessions: 'runs',
  'cost/hardware': 'deep-dive/cost',
  'criteria/scope': 'deep-dive/security',
};
export function proverMoved(section: string | null | undefined, item?: string | null): string | null {
  const to = PROVER_MOVED[`${section}/${item}`] ?? PROVER_MOVED[section ?? ''];
  if (to) return to;
  const quotes = section === 'criteria' ? /^(.+)-(?:evidence|why)$/.exec(item ?? '') : null;
  return quotes ? `deep-dive/${quotes[1]}` : null;
}
export const prover = (id: string, section?: string | null): string =>
  href(['p', id, ...(proverMoved(section)?.split('/') ?? [section])]);
/* a criterion's row opened on a prover's page */
export const criterion = (id: string, name: string): string => href(['p', id, 'criteria', slug(name)]);
export const model = (id: string): string => href(['m', id]);
export const side = (a?: string | null, b?: string | null): string => href(['side', a, b]);
export const notRun = (reason?: string | null): string => href(['not-run', reason ? slug(reason) : null]);
export const learn = (step?: string | number | null, proverId?: string | null): string =>
  href(['learn', step], proverId ? { prover: proverId } : undefined);
export const term = (word?: string | null): string => href(['glossary', word ? slug(word) : null]);
export const key = (kind: string, id: string): string => `${kind}:${id}`;

/* an address taken apart: its path parts (decoded, lower case) and its query */
export type Route = { path: string[]; q: URLSearchParams; key: string };
export function parse(address: string): Route {
  const h = String(address ?? '').replace(/^\/+/, '');
  const i = h.indexOf('?');
  const q = new URLSearchParams(i < 0 ? '' : h.slice(i + 1));
  const path = (i < 0 ? h : h.slice(0, i))
    .split('/')
    .filter(Boolean)
    .map((p) => {
      try {
        return decodeURIComponent(p).toLowerCase();
      } catch {
        return p.toLowerCase();
      }
    });
  return { path, q, key: path.join('/') };
}

/* the address written one way */
export const canonical = (address: string): string => {
  const r = parse(address);
  return href(r.path, r.q);
};
