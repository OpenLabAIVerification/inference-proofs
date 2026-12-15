/* Every address of the app written as real HTML at build time, so a page reads without JavaScript, has its own title,
   description, canonical address and share tags, and works on any static host: <out>/<address>/index.html, and
   <out>/404.html for an address nothing answers. A prover's page names its own share picture (src/share/), every
   other page the home's. The client hydrates a page when the address shown is the one it was
   written for (entry-client.tsx); the continuous values of the pages (a fitted size, a place on a chart, a model's
   ink) are rules of one stylesheet, <out>/vars.css, so no element carries a style attribute. Beside the pages: the
   sitemap (every address), llms.txt (the site in a few lines for agents) and a check that every redirect of
   web/vercel.json leads to a page written here or a file served as it is. */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { sizeOf, stampOf } from '../src/share/png.ts';

/* a share picture a page asks for: its file under the site's root, what it shows in words, and the stamp of what it
   is drawn from (src/share/draw.tsx); the home's has none */
export type Share = { file: string; alt: string; stamp?: string };
export type Page = { html: string; title: string; description: string; share?: Share | null };
export interface ServerEntry {
  loadData(dir: string): unknown;
  addresses(data: unknown): Promise<string[]>;
  render(address: string, data: unknown): Promise<Page>;
  varsCss(): string;
  unstable(data: unknown): Promise<string[]>;
  LOST: string;
}

const esc = (t: string): string =>
  t.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] ?? c);

/* the share picture of a page with none of its own (public/og/home.png) */
export const HOME: Share = {
  file: 'og/home.png',
  alt: 'The wordmark of Inference Proofs, with the address inferenceproofs.ai',
};
/* a share picture as a page names it: its size is read from the file */
export type Picture = { file: string; alt: string; width: number; height: number };

/* The picture a page asks for, as the build holds it (public/ is copied to `out` before the pages are written), or
   null: the file is missing, or its stamp is not the one the page gives, so it was painted from other words or
   figures than the data's (npm run cards:og paints it again). */
export function pictureIn(out: string, share: Share): Picture | null {
  const file = path.join(out, share.file);
  if (!existsSync(file)) return null;
  const png = readFileSync(file);
  if (share.stamp !== undefined && stampOf(png) !== share.stamp) return null;
  return { file: share.file, alt: share.alt, ...sizeOf(png) };
}

type At = { site: string; address: string; picture: Picture };

/* the head of a page: its title and description, then, where it has an address of its own (null for the lost page),
   its canonical address and its share tags */
function headOf(p: Page, base: string, at: At | null): string {
  const lines = [
    `<title>${esc(p.title)}</title>`,
    `<meta name="description" content="${esc(p.description)}">`,
    `<link rel="stylesheet" href="${base}vars.css">`,
  ];
  if (at) {
    const url = `${at.site}${at.address}`;
    const image = `${at.site}/${at.picture.file}`;
    lines.push(
      `<link rel="canonical" href="${esc(url)}">`,
      '<meta property="og:type" content="website">',
      '<meta property="og:site_name" content="Inference Proofs">',
      `<meta property="og:title" content="${esc(p.title)}">`,
      `<meta property="og:description" content="${esc(p.description)}">`,
      `<meta property="og:url" content="${esc(url)}">`,
      `<meta property="og:image" content="${esc(image)}">`,
      '<meta property="og:image:type" content="image/png">',
      `<meta property="og:image:width" content="${at.picture.width}">`,
      `<meta property="og:image:height" content="${at.picture.height}">`,
      `<meta property="og:image:alt" content="${esc(at.picture.alt)}">`,
      '<meta name="twitter:card" content="summary_large_image">',
      `<meta name="twitter:image" content="${esc(image)}">`,
      `<meta name="twitter:image:alt" content="${esc(at.picture.alt)}">`,
    );
  }
  return lines.join('\n');
}

/* the page: the template Vite wrote, with the address's markup and head */
export function page(template: string, p: Page, base: string, at: At | null, lost = false): string {
  const head = headOf(p, base, at);
  const out = template
    .replace(/<title>[^<]*<\/title>/, () => head)
    .replace('<div id="root"></div>', () => `<div id="root">${p.html}</div>`)
    /* the lost page is not the page of the address it is served at: drawn fresh, unseen until drawn (app/fresh.ts) */
    .replace(/<html\b/, (m) => (lost ? `${m} data-fresh=""` : m));
  if (out === template || !out.includes(p.html) || (lost && !out.includes('<html data-fresh=""')))
    throw new Error('the template has no <html>, no <title> or no <div id="root"></div>');
  return out;
}

/* the file an address is written to: '/' -> index.html, '/p/flashprove' -> p/flashprove/index.html */
export function fileOf(address: string): string {
  const parts = address.split('/').filter(Boolean);
  for (const p of parts) if (p === '.' || p === '..' || p.includes('\\')) throw new Error(`not an address: ${address}`);
  return path.join(...parts, 'index.html');
}

/* the sitemap: every address written */
export function sitemap(site: string, list: readonly string[]): string {
  const urls = list.map((a) => `<url><loc>${esc(`${site}${a}`)}</loc></url>\n`).join('');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}</urlset>\n`;
}

/* llms.txt: what the site is, then its places and the page of each prover, model and article, with their titles */
const LLMS_HEAD = [
  '# Inference Proofs',
  '',
  '> An open benchmark for provable inference on open-weights models.',
  '',
  'Systems are compared within one model. Passing the six checks does not certify AI safety. Read each',
  "system's scope, sample sizes, grades and source records before citing a result.",
  '',
  '## Pages',
  '',
];
const LISTED = /^\/([a-z-]*|axes\/size\/proving|[pm]\/[a-z0-9.-]+|learn\/read\/[a-z0-9-]+)$/;
type ListedPage = { address: string; page: Pick<Page, 'title' | 'description'> };
export function llms(site: string, pages: readonly ListedPage[]): string {
  const lines = pages
    .filter(({ address }) => LISTED.test(address))
    .map(({ address, page: p }) => `- [${p.title}](${site}${address})${p.description ? `: ${p.description}` : ''}`);
  return [
    ...LLMS_HEAD,
    ...lines,
    '',
    '## Records',
    '',
    '- [Source repository](https://github.com/OpenLabAIVerification/inference-proofs)',
    `- [Sitemap](${site}/sitemap.xml)`,
    '',
  ].join('\n');
}

/* every redirect of web/vercel.json leads to an address written here or a file served as it is (a pattern's, with
   :name in it, is the host's to fill and is left) */
export function strayRedirects(vercel: string, written: ReadonlySet<string>, out: string): string[] {
  const config: unknown = JSON.parse(readFileSync(vercel, 'utf8'));
  const redirects =
    typeof config === 'object' && config !== null && 'redirects' in config && Array.isArray(config.redirects)
      ? (config.redirects as unknown[])
      : [];
  const stray: string[] = [];
  for (const r of redirects) {
    const to = typeof r === 'object' && r !== null && 'destination' in r ? String(r.destination) : '';
    if (to.includes(':')) continue;
    const address = to.split(/[?#]/)[0] ?? '';
    if (!written.has(address) && !existsSync(path.join(out, address))) stray.push(to);
  }
  return stray;
}

export async function prerender(
  entry: ServerEntry,
  o: { data: string; out: string; base: string; site: string; vercel: string },
): Promise<number> {
  const template = readFileSync(path.join(o.out, 'index.html'), 'utf8');
  const data = entry.loadData(o.data);
  const list = await entry.addresses(data);
  if (new Set(list).size !== list.length) throw new Error('an address is listed twice');
  const written: ListedPage[] = [];
  const home = pictureIn(o.out, HOME);
  if (!home) throw new Error(`the build holds no ${HOME.file}`);
  /* a page whose own picture is not the one its data draws names the home's: no page shows a picture of other figures */
  const stale = new Set<string>();
  for (const address of list) {
    const p = await entry.render(address, data);
    const own = p.share ? pictureIn(o.out, p.share) : null;
    if (p.share && !own) stale.add(p.share.file);
    const file = path.join(o.out, fileOf(address));
    mkdirSync(path.dirname(file), { recursive: true });
    writeFileSync(file, page(template, p, o.base, { site: o.site, address, picture: own ?? home }));
    written.push({ address, page: { title: p.title, description: p.description } });
  }
  if (stale.size)
    console.warn(
      `cards: these share pictures are not drawn from this data, their pages name ${HOME.file} (npm run cards:og):\n${[...stale].join('\n')}`,
    );
  /* an address nothing answers: the page of the lost view, drawn again by the client at the address typed */
  writeFileSync(path.join(o.out, '404.html'), page(template, await entry.render(entry.LOST, data), o.base, null, true));
  writeFileSync(path.join(o.out, 'sitemap.xml'), sitemap(o.site, list));
  writeFileSync(path.join(o.out, 'llms.txt'), llms(o.site, written));
  const stray = strayRedirects(o.vercel, new Set(list), o.out);
  if (stray.length)
    throw new Error(`web/vercel.json redirects to addresses the build did not write:\n${stray.join('\n')}`);
  writeFileSync(path.join(o.out, 'vars.css'), entry.varsCss());
  /* a choice of words or of a line break is one for every engine (lib/measure.ts); checked once vars.css is written, as
     the check draws every card a second time */
  const flips = await entry.unstable(data);
  if (flips.length)
    throw new Error(`these cards would choose other words or line breaks in a wider canvas:\n${flips.join('\n')}`);
  return list.length + 1;
}
