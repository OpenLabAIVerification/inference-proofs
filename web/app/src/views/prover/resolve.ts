/* The site's own markup (data/prover.json, the view's sentences) resolved before it is drawn: a link of the site
   (data-to="page#anchor") leads to its place here, a link that leaves the site inside the site's words is drawn as
   every other one, and the table of stated bounds names itself and each of its links. Markup in, markup out: what
   comes out goes through the data boundary (app/words.ts retireHtml) before it is drawn. */
import { href, prover, term as termAddr } from '../../app/addr';

/* the site's anchors on the rules' page: a check, a criterion, else a figure */
/* the site's anchors on a prover's page, and the section each one is */
const PAGE_ANCHOR: Readonly<Record<string, string>> = {
  checks: 'checks',
  fidelity: 'fidelity',
  scope: 'criteria/scope',
  proved: 'fidelity',
  tokens: 'cost',
  'one-time': 'cost',
  parts: 'cost',
  glyph: 'criteria',
  statement: 'statement',
  sessions: 'sessions',
};

/* where a link of the site leads, the address of the page it names */
function addressOf(id: string, page: string, anchor: string): string {
  switch (page) {
    case 'glossary':
      return termAddr(anchor);
    case 'model':
      return href(['m', anchor]);
    case 'mandate':
      return href('about');
    case 'page':
      return prover(id, PAGE_ANCHOR[anchor] ?? (/^ck-/.test(anchor) ? 'checks' : null));
    case 'statement':
      return href(['learn', 'read', 'statement']);
    default:
      return href(['learn', 'read', page]);
  }
}
const toHref = (url: (a: string) => string, id: string, to: string): { href: string; cls: string } => {
  const [page = '', anchor = ''] = to.split('#');
  return { href: url(addressOf(id, page, anchor)), cls: page === 'glossary' ? 'term' : 'lnk' };
};

export const esc = (t: string | number | null | undefined): string =>
  String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] ?? c);
const ENTITY: Readonly<Record<string, string>> = { amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'", nbsp: '\u00a0' };
const unesc = (t: string): string => t.replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_m, e: string) => ENTITY[e] ?? '');
const textOf = (html: string): string => unesc(html.replace(/<[^>]*>/g, ''));

const attr = (tag: string, name: string): string | null => {
  const m = new RegExp(`\\s${name}="([^"]*)"`).exec(tag);
  return m ? (m[1] ?? '') : null;
};
const addClass = (tag: string, cls: string): string => {
  const was = attr(tag, 'class');
  if (was == null) return tag.replace(/>$/, ` class="${cls}">`);
  const list = was.split(/\s+/).filter(Boolean);
  return list.includes(cls) ? tag : tag.replace(/\sclass="[^"]*"/, ` class="${[...list, cls].join(' ')}"`);
};

/* the table of stated bounds: it names itself, and each of its links says its row and its column */
function nameBounds(table: string): string {
  const heads = [
    ...(/<thead>([\s\S]*?)<\/thead>/.exec(table)?.[1] ?? '').matchAll(/<(t[hd])\b[^>]*>([\s\S]*?)<\/\1>/g),
  ].map((m) => textOf(m[2] ?? '').trim());
  const named = table.replace(/^<table\b[^>]*>/, (t) => t.replace(/>$/, ' aria-label="Stated security scope">'));
  const row = (tr: string, inner: string): string => {
    const rh = /<th\b[^>]*>([\s\S]*?)<\/th>/.exec(inner);
    const rhText = rh ? textOf(rh[1] ?? '').trim() : '';
    let i = -1;
    const cells = inner.replace(/<(t[hd])\b[^>]*>[\s\S]*?<\/\1>/g, (cell) => {
      i++;
      const label = (text: string): string => `${textOf(text).trim()}: ${rhText ? `${rhText}, ` : ''}${heads[i] ?? ''}`;
      return cell.replace(/<a\b[^>]*>([\s\S]*?)<\/a>/g, (a, text: string) =>
        a.replace(/^<a\b[^>]*>/, (open) => `${open.slice(0, -1)} aria-label="${esc(label(text))}">`),
      );
    });
    return tr.replace(inner, () => cells);
  };
  return named.replace(
    /<tbody>([\s\S]*?)<\/tbody>/,
    (_all, body: string) => `<tbody>${body.replace(/<tr\b[^>]*>([\s\S]*?)<\/tr>/g, row)}</tbody>`,
  );
}

/* x: the markup is the site's words of a .prover-x block (a link that leaves the site is drawn as every other one,
   the table of stated bounds is named) */
export function resolveHtml(html: string, id: string, url: (a: string) => string, x: boolean): string {
  /* a link into the checks page (the rules, not a place here) keeps its words, unlinked */
  const kept = html.replace(/<a\b[^>]*\sdata-to="checks(?:#[^"]*)?"[^>]*>([\s\S]*?)<\/a>/g, '$1');
  const h = kept.replace(/<a\b[^>]*\sdata-to="[^"]*"[^>]*>/g, (tag) => {
    const r = toHref(url, id, attr(tag, 'data-to') ?? '');
    const t = tag
      .replace(/\sdata-to="[^"]*"/, '')
      .replace(/\shref="[^"]*"/, '')
      .replace(/>$/, ` href="${esc(r.href)}">`);
    return addClass(t, r.cls);
  });
  if (!x) return h;
  return h
    .replace(/<table\b[^>]*\sdata-c="[^"]*\bscard\b[^"]*"[^>]*>[\s\S]*?<\/table>/g, nameBounds)
    .replace(/<a\b[^>]*>/g, (tag) => {
      const hr = attr(tag, 'href');
      if (!hr || !/^http/.test(hr) || /\bqt\b/.test(attr(tag, 'data-c') ?? '')) return tag;
      return addClass(tag, 'ext');
    });
}
