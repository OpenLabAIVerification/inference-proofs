/* The share pictures as the server draws them: one a prover, each a whole document (the markup of Share.tsx and its
   one sheet; the faces are linked) that a browser only has to paint. A picture's stamp is the hash of its document:
   the picture committed under public/og/p/ carries the stamp it was painted from (png.ts), so a picture whose words,
   figures or sheet have changed since is known without a browser. make.ts paints them; share.test.ts and the build
   check them. Node only. */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { renderToStaticMarkup } from 'react-dom/server';
import { type Board, board } from '../app/board';
import { words } from '../app/words';
import { edition, label, proverFront, type Sys, type World, world } from '../card/model';
import { type DataName, parse } from '../data/load';
import { type Art, Share } from './Share';
import css from './share.css?raw';

export { SIZE } from './Share';

export type Picture = {
  id: string;
  /* where it is served, under the site's root: public/<file> */
  file: string;
  /* what it shows, in words (og:image:alt) */
  alt: string;
  html: string;
  stamp: string;
};

/* a prover's id is a part of its picture's path */
const ID = /^[a-z0-9][a-z0-9.-]*$/;
export const FOLDER = 'og/p';

/* the figure of STANDARD.md §4.2 each figure of the card's row is, by its part */
const FIGURE: Partial<Record<string, number>> = { 'verify-time': 13, 'proof-size': 14, fidelity: 16 };

/* What the picture shows, in the card's words: the sentence the card's control reads (card/model label), then the
   line under the numeral, the three figures, the criteria by grade and the stamp. A figure the record
   lacks is said once: not again when the sentence already names it missing (an incomplete row). X reads 420
   characters of it at most (share.test.ts). */
export function alt(w: World, s: Sys): string {
  const f = proverFront(w, s, 'hand');
  const said = label(w, { kind: 'prover', data: s }, 'front');
  const note = f.proving.at === 'figure' && f.proving.note ? ` ${f.proving.note}.` : '';
  const figs = f.figs.items.flatMap((x) => {
    const v = x.value;
    if (v.at === 'figure') return [`${x.label}: ${[v.numeral, v.unit].filter(Boolean).join(' ')}.`];
    const name = s.incomplete.find((m) => m.figure === FIGURE[x.part])?.name;
    return name && said.includes(name) ? [] : [`${x.label}: ${v.words}.`];
  });
  /* the criteria by grade, in the card's order of first meeting: "Mostly met: Integrity, Fidelity." */
  const grades = new Map<string, string[]>();
  for (const c of f.criteria) grades.set(c.grade, [...(grades.get(c.grade) ?? []), c.name]);
  const criteria = [...grades].map(([k, names]) => `${k}: ${names.join(', ')}.`);
  const stamp = `${edition(w)}, data through ${w.ip.release.date}.`;
  return [`${said}${note}`, ...figs, ...criteria, stamp].join(' ');
}

/* the marks the site serves (web/app/public/), as text, by their path there */
const MARKS: Record<string, string> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>(['../../public/publishers/*.svg', '../../public/members/*.svg'], {
      query: '?raw',
      import: 'default',
      eager: true,
    }),
  ).map(([k, v]) => [k.replace('../../public/', ''), v]),
);

/* a publisher's mark, inlined: the organisation's own, or GitHub's beside a person's account */
function art(w: World, s: Sys): Art | null {
  const p = proverFront(w, s, 'hand').publisher;
  if (!p) return null;
  const file = p.kind === 'person' ? 'publishers/github.svg' : p.mark;
  if (!file) return null;
  const body = MARKS[file];
  const box = body && /viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)\s*"/.exec(body);
  if (!body || !box) throw new Error(`${file}: a mark is an SVG file of the site with a viewBox`);
  return {
    src: `data:image/svg+xml;base64,${Buffer.from(body).toString('base64')}`,
    ratio: Number(box[1]) / Number(box[2]),
  };
}

export function picture(w: World, s: Sys): Picture {
  if (!ID.test(s.id)) throw new Error(`not an id a picture's file can take: ${s.id}`);
  const html = [
    '<!doctype html><html lang="en"><head><meta charset="utf-8">',
    '<link rel="stylesheet" href="/fonts/faces.css">',
    `<style>${css}</style></head>`,
    `<body>${renderToStaticMarkup(<Share w={w} s={s} art={art(w, s)} />)}</body></html>`,
  ].join('\n');
  return {
    id: s.id,
    file: `${FOLDER}/${s.id}.png`,
    alt: alt(w, s),
    html,
    stamp: `sha256:${createHash('sha256').update(html).digest('hex')}`,
  };
}

/* the world the pictures are drawn in: the one the site's cards are (entry-server.tsx) */
export const worldOf = (b: Board, view: World['view'], note: World['note']): World =>
  world({ ip: b.ip, view, note, words });

/* every picture of the data in a folder (web/app/data): one a prover of the board */
export function pictures(dir: string): Picture[] {
  const read = <K extends DataName>(name: K) => parse(name, readFileSync(path.join(dir, `${name}.json`), 'utf8'));
  const b = board(read('ip'));
  const w = worldOf(b, read('view'), read('note'));
  return b.systems.map((s) => picture(w, s));
}
