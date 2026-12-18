/* The small pieces of a prover's page: a figure with its unit, the three kinds of link (a place of the site, a word of
   the glossary or a rule, a link that leaves the site), the site's own words, an empty place, a line of a list, a
   drawing's frame.

   Text: each text node the code writes goes through `T` (app/words.ts `words`: the retired words changed, a number
   joined to its unit); markup the data holds goes through `html()`, which resolves its links (resolve.ts) and retires
   its words, and is drawn by <Html>, the one element written with raw markup. */
import { createContext, Fragment, type ReactNode, useContext } from 'react';
import { term as termAddr } from '../../app/addr';
import { url } from '../../app/nav';
import { retireHtml, words } from '../../app/words';
import { val } from '../../card/model';
import type { Figure } from '../../data/ip';
import type { View } from '../../data/view';
import { Html } from '../../frame/Html';
import { A } from '../../frame/link';
import { cx } from '../../lib/cx';
import type { SafeHtml } from '../../lib/safe-html';
import { type Kind, nilWord, num, UNIT } from './figures';
import { blob } from './names';
import { resolveHtml } from './resolve';

/* a text node, its words retired */
export const T = (t: string): string => words(t);
/* the site's markup, its links resolved and its words retired: x for the words a .prover-x block holds */
export const html = (h: string | null | undefined, id: string, x = false): SafeHtml =>
  retireHtml(resolveHtml(words(h ?? ''), id, url, x));

/* ---------------- figures ---------------- */
/* '40.85', '×' -> the frame's .fig; a unit is always there */
export function F({ n, u, cls }: { n: string; u?: string | null | undefined; cls?: string | undefined }) {
  return (
    <span className={cx('fig', cls)}>
      <b>{n}</b>
      {u === '×' ? <i className="x">×</i> : null}
      {u && u !== '×' ? <i>{u}</i> : null}
    </span>
  );
}
/* a figure of the board in its kind's unit, or why there is none */
export function FigOf({ o, kind, cls }: { o: Figure | null | undefined; kind: Kind; cls?: string | undefined }) {
  const v = val(o);
  if (v == null)
    return (
      <span className={cx('fig is-nil', cls)}>
        <b>{nilWord(o)}</b>
      </span>
    );
  return <F n={num(v, kind)} u={UNIT[kind].u} cls={cls} />;
}
/* a GPU time restated as the card states it: "= 40.85× serving it". The multiple is the board's. */
export function Eq({ o }: { o: Figure | null | undefined }) {
  const v = val(o);
  if (v == null) return null;
  return (
    <p className="prover-eq">
      {'= '}
      <F n={num(v, 'x')} u="×" />
      <span>vs. serving</span>
    </p>
  );
}

/* ---------------- links ---------------- */
/* a link that leaves the site; a link named like others on the page (source, record, manifest) says which one it is */
export function Out({
  href,
  cls = 'ext',
  label,
  children,
}: {
  href: string;
  cls?: string;
  label?: string | undefined;
  children: ReactNode;
}) {
  return (
    <a className={cls} href={href} target="_blank" rel="noopener noreferrer" aria-label={label || undefined}>
      {children}
    </a>
  );
}
const ViewContext = createContext<View | null>(null);
export const ViewData = ViewContext.Provider;
function useView(): View {
  const v = useContext(ViewContext);
  if (!v) throw new Error('the page draws inside <ViewData>');
  return v;
}
/* a file of the repository: 'record' unless named */
export function Rec({ path, label, children }: { path: string; label?: string | undefined; children?: ReactNode }) {
  const v = useView();
  return (
    <Out href={blob(v, path)} label={label}>
      {children ?? 'record'}
    </Out>
  );
}
/* a word of the glossary */
export function Term({ word, label, children }: { word: string; label?: string | undefined; children?: string }) {
  return (
    <A className="term" href={termAddr(word)} aria-label={label || undefined}>
      {T(children ?? word)}
    </A>
  );
}

/* ---------------- the site's own words, and an empty place ---------------- */
export function X({ h, id }: { h: string; id: string }) {
  return <Html as="div" className="prover-x" html={html(h, id, true)} />;
}
export function None({ children }: { children: string }) {
  return <p className="prover-none empty">{T(children)}</p>;
}
export const NoRecord = ({ what }: { what: string }) => <None>{`No ${what} recorded for this prover.`}</None>;
/* an extracted passage says which record it was read from (the file's name: its path is the link) */
export function ReadFrom({ path }: { path: string | null | undefined }) {
  if (!path) return null;
  return (
    <p className="prover-from">
      <span className="label">Source record</span>{' '}
      <Rec path={path} label={`record ${path}`}>
        {String(path).split('#')[0]?.split('/').pop()}
      </Rec>
    </p>
  );
}
/* a line of a list of a fold: printed when it says something */
/* a value read from the publisher's words: "Read as" what we read, then the quotes it rests on, each linked */
export function ReadAsLine({ r }: { r: { words: string; quotes: { url: string; text: string }[] } | null }) {
  if (!r) return null;
  return (
    <>
      {T(r.words)}
      {r.quotes.map((q, i) => (
        <Fragment key={q.url}>
          {i ? ' ' : null}
          <Out href={q.url} cls="ext prover-qt">{`“${q.text}”`}</Out>
        </Fragment>
      ))}
    </>
  );
}

export function Kv({ k, children }: { k: ReactNode; children: ReactNode }) {
  if (children == null || children === '' || children === false) return null;
  return (
    <div>
      <dt className="label">{k}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/* ---------------- drawings ---------------- */
export function Svg({ h, label, cls, children }: { h: number; label: string; cls?: string; children: ReactNode }) {
  return (
    <svg className={cx('prover-plot', cls)} width="100%" height={h} role="img" aria-label={label}>
      {children}
    </svg>
  );
}
