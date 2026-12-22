/* The site's text as Who runs it, the glossary and Autoresearch draw it: its retired words changed, each of its links
   (data-t, data-to) leading somewhere here or, where it led to a rule (the rules are not drawn here), its words alone,
   and the names it holds unlinked made links: a prover, a model, a system not run, a term of the glossary. The only
   module of these places that writes markup; what it writes is SafeHtml. */
import { href, slug } from '../../app/addr';
import type { Board } from '../../app/board';
import { url } from '../../app/nav';
import { retireHtml, words } from '../../app/words';
import { shortModel } from '../../card/model';
import { assertNever } from '../../lib/assert';
import type { SafeHtml } from '../../lib/safe-html';
import type { Reference } from './reference';
import { esc, first, plain, plainHalf } from './text';

/* a small card a text names */
export type CardRef = { kind: 'prover' | 'model' | 'notrun'; id: string };

/* a text drawn: its markup, and the terms it links that open in place (a.term[data-term]) */
export type Text = { html: SafeHtml; terms: readonly string[] };

/* self: the id of what the text is about (never linked to itself); seen: the terms linked so far in the item (a term
   is linked once an item); auto: false leaves unlinked names alone */
export type Ctx = { self: string | null; seen: Set<string>; auto: boolean };
export const ctxOf = (self: string | null = null, auto = true): Ctx => ({ self, seen: new Set(), auto });

/* where a link of the site's text leads: a term opens in place, anything else is a link, a rule nowhere (its words
   stay) */
export type Target = { t: 'term'; id: string; href: string } | { t: 'link'; href: string } | { t: 'none' };

export type Markup = {
  rich(h: string | null | undefined, ctx: Ctx): Text;
  /* the text of markup with its words changed and its tags taken off (its entities stay: it is markup still): all of
     it, its first sentence, or what the first sentence of a formula's row means */
  bare(h: string | null | undefined, cut: 'all' | 'first' | 'half'): SafeHtml;
  /* the data's markup as it stands, its words changed */
  markup(h: string): SafeHtml;
  target(t: string, to: string): Target;
  /* the cards a text names (provers, models, systems not run), in the order it names them */
  namedIn(h: string): CardRef[];
};

const escRe = (n: string): string => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const reOf = (n: string, flags = ''): RegExp => new RegExp(`(^|[^A-Za-z0-9-])(${escRe(n)})(?![A-Za-z0-9])`, flags);

/* glossary terms that are safe to find in running text: more than one word, or a word that means one thing */
const ONE_WORD = [
  'Soundness',
  'Completeness',
  'Commitment',
  'Quantization',
  'Harness',
  'Adapter',
  'Sumcheck',
  'Witness',
  'Lean',
  'Fiat-Shamir',
  'FRI',
  'AIR',
];
const NO_TERM = [
  'Not decided',
  'Not met',
  'Not stated',
  'Next step',
  'Read as',
  'Number format',
  'Shown above',
  'Missing for Met',
  'Not decided (check)',
  'Passed (check)',
  'Failed (check)',
  'Met, Mostly met, Partly met',
  'Cost vs serving',
  'Proving vs serving',
  'Fidelity figure',
  'Trust assumptions',
  'Formally verified',
  'Glyph',
];
type Named = { n: string; kind: CardRef['kind']; id: string; href: string };
type Pat =
  | { t: 'card'; re: RegExp; n: string; key: string; href: string }
  | { t: 'term'; re: RegExp; n: string; key: string; term: string };

/* the words the names of a prover's versions start with: 'FlashProve' of 'FlashProve 2' and 'FlashProve 1' */
function sharedName(names: readonly string[]): string {
  const [first = [], ...rest] = names.map((n) => n.split(' '));
  const end = first.findIndex((w, i) => rest.some((r) => r[i] !== w));
  return first.slice(0, end < 0 ? first.length : end).join(' ');
}

export function markup(B: Board, ref: Reference): Markup {
  const IP = B.ip;
  const T = ref.terms;

  const named: Named[] = [];
  for (const s of B.systems) {
    const at = { kind: 'prover', id: s.id, href: href(['p', s.id]) } as const;
    named.push({ n: s.name, ...at });
    /* a prover named without its version is its current one */
    const bare = s.older.length ? sharedName([s.name, ...s.older.map((v) => v.name)]) : '';
    if (bare && bare !== s.name) named.push({ n: bare, ...at });
  }
  for (const r of B.rungs) {
    named.push({ n: r.model, kind: 'model', id: r.id, href: href(['m', r.id]) });
    if (shortModel(r.model) !== r.model)
      named.push({ n: shortModel(r.model), kind: 'model', id: r.id, href: href(['m', r.id]) });
  }
  for (const n of IP.not_run)
    named.push({ n: n.name, kind: 'notrun', id: n.id, href: href(['not-run', slug(n.reason)]) });

  const auto = T.list.filter(
    (t) =>
      !NO_TERM.includes(t.name) &&
      !/ check$/.test(t.name) &&
      (/[ -]/.test(t.name) || ONE_WORD.includes(t.name)) &&
      t.name.length < 34,
  );
  const pats: Pat[] = [
    ...named.map((x): Pat => ({ t: 'card', re: reOf(x.n), n: x.n, key: `${x.kind}:${x.id}`, href: x.href })),
    ...auto.map((x): Pat => ({ t: 'term', re: reOf(x.name, 'i'), n: x.name, key: `t:${x.id}`, term: x.id })),
  ].sort((a, b) => b.n.length - a.n.length);

  const termA = (id: string, to: string, word: string): string =>
    `<a class="term" data-term="${esc(id)}" href="${url(to)}">${word}</a>`;

  function target(t: string, to: string): Target {
    if (t === 'term') {
      const tm = T.find(to);
      return tm ? { t: 'term', id: tm.id, href: href(['glossary', tm.id]) } : { t: 'link', href: href(['glossary']) };
    }
    switch (t) {
      case 'rule':
      case 'compare':
        return { t: 'none' };
      case 'about':
        return { t: 'link', href: ref.aboutAnchor(to) ?? href(['about']) };
      case 'read':
        return { t: 'link', href: href(['learn', 'read', to.split('#')[0]]) };
      case 'prover':
        return { t: 'link', href: href(['p', to]) };
      case 'model':
        return { t: 'link', href: href(['m', to]) };
      case 'learn':
        return { t: 'link', href: href(['learn']) };
      case 'auto':
        return { t: 'link', href: href(['autoresearch']) };
      default:
        return { t: 'link', href: '/' };
    }
  }
  /* a link of the site's text, as it opens here (null: it leads nowhere here, its words stay); the terms it opens are
     noted */
  function linkTag(attrs: string, terms: string[]): string | null {
    const t = /data-t="([^"]*)"/.exec(attrs)?.[1];
    const to = (/data-to="([^"]*)"/.exec(attrs)?.[1] ?? '').replace(/&amp;/g, '&');
    if (t === 'ext') {
      const hr = /href="([^"]*)"/.exec(attrs)?.[1] ?? '';
      return `<a class="ext" href="${hr}" target="_blank" rel="noopener noreferrer">`;
    }
    const g = target(t ?? '', to);
    switch (g.t) {
      case 'term':
        terms.push(g.id);
        return `<a class="term" data-term="${esc(g.id)}" href="${url(g.href)}">`;
      case 'link':
        return `<a class="lnk" href="${url(g.href)}">`;
      case 'none':
        return null;
      default:
        return assertNever(g);
    }
  }
  /* a grade the text names, as the cards print it */
  const gradeTag = (name: string): string =>
    `<span class="mark"><i class="cell ${GRADE_INK[name] ?? 'is-hollow'}" aria-hidden="true"></i><b>${esc(name)}</b></span>`;

  function rich(h: string | null | undefined, ctx: Ctx): Text {
    const local = new Set<string>();
    const keep: string[] = [];
    const terms: string[] = [];
    const hold = (html: string): string => {
      keep.push(html);
      return `${keep.length - 1}`;
    };
    let inA = 0;
    const drawText = (part: string): string => {
      let t = words(part);
      if (inA || !ctx.auto) return t;
      for (const p of pats) {
        if (p.t === 'term' ? ctx.seen.has(p.key) || ctx.self === p.term : local.has(p.key)) continue;
        const m = p.re.exec(t);
        if (!m) continue;
        const at = m.index + (m[1] ?? '').length;
        const word = m[2] ?? '';
        let a: string;
        if (p.t === 'term') {
          a = termA(p.term, href(['glossary', p.term]), word);
          terms.push(p.term);
          ctx.seen.add(p.key);
        } else {
          a = `<a class="rules-ref" href="${url(p.href)}">${word}</a>`;
          local.add(p.key);
        }
        t = t.slice(0, at) + hold(a) + t.slice(at + word.length);
      }
      return t;
    };
    /* each open link, drawn or not: the end of one that leads nowhere is dropped with it */
    const open: boolean[] = [];
    const drawTag = (part: string): string => {
      if (/^<a\b/.test(part)) {
        inA++;
        const tag = linkTag(part, terms);
        open.push(tag != null);
        return tag ?? '';
      }
      if (part === '</a>') {
        inA = Math.max(0, inA - 1);
        return open.pop() === false ? '' : part;
      }
      const g = /^<span data-grade="([^"]*)">/.exec(part);
      return g ? `${gradeTag(g[1] ?? '')}<span class="rules-gsp">` : part;
    };
    const out = (h ?? '')
      .replace(/&#x27;/g, "'")
      .split(/(<[^>]+>)/)
      .map((part) => (part[0] === '<' ? drawTag(part) : drawText(part)))
      .join('')
      .replace(/(\d+)/g, (_m, i: string) => keep[Number(i)] ?? '');
    return { html: retireHtml(out), terms };
  }

  function bare(h: string | null | undefined, cut: 'all' | 'first' | 'half'): SafeHtml {
    const t = plain(rich((h ?? '').replace(/<span data-grade="[^"]*"><\/span>/g, ''), ctxOf(null, false)).html);
    if (cut === 'all') return retireHtml(t);
    return retireHtml(cut === 'first' ? first(t) : plainHalf(first(t)));
  }

  function namedIn(h: string): CardRef[] {
    const t = plain(h);
    const out: Array<CardRef & { at: number }> = [];
    const got = new Set<string>();
    for (const x of named) {
      if (got.has(x.kind + x.id)) continue;
      const m = reOf(x.n).exec(t);
      if (m) {
        got.add(x.kind + x.id);
        out.push({ kind: x.kind, id: x.id, at: m.index });
      }
    }
    return out.sort((a, b) => a.at - b.at).map(({ kind, id }) => ({ kind, id }));
  }

  return { rich, bare, markup: retireHtml, target, namedIn };
}

/* a grade's ink, as the cards print it */
export const GRADE_INK: Readonly<Record<string, string>> = {
  Met: 'is-green',
  'Mostly met': 'is-amber',
  'Partly met': 'is-amber is-lower',
  'Not met': 'is-red',
  Failed: 'is-red',
  'Not stated': 'is-red is-open',
  'Not decided': 'is-hollow',
};
