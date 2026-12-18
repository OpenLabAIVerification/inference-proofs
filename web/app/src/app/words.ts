/* The site's text with its retired words changed when drawn: the stored text stays the site's.
   glyph and petal are criteria and criterion, Level 1 is the ladder, a rung is a model, a system page is a prover's page,
   a row is a prover's card. Then numbers are joined to their units (nb). */
import { nb } from '../lib/format';
import { SafeHtml } from '../lib/safe-html';

/* "the glyph shows" names the five criteria: the verb agrees with a plural */
const PLURAL: Readonly<Record<string, string>> = {
  shows: 'show',
  grades: 'grade',
  records: 'record',
  'never changes': 'never change',
};

const WORDS: ReadonlyArray<readonly [RegExp, string | ((...m: string[]) => string)]> = [
  [/The glyph is a five-petal summary showing/g, 'The five criteria show'],
  [
    /The petals are never summed into a single score, and the glyph never changes/g,
    'The criteria are never summed into a single score, and they never change',
  ],
  [
    /\b([Tt])he glyph (shows|grades|records|never changes)\b/g,
    (_m: string, t: string, v: string) => `${t}he criteria ${PLURAL[v] ?? v}`,
  ],
  [/\bThe petals are\b/g, 'The criteria are'],
  [/\bGlyph grading rules\b/g, 'The grading rules of the criteria'],
  [/\ba glyph grade\b/g, "a criterion's grade"],
  [/\bA petal grade\b/g, 'A grade'],
  [/\b(?:glyph|Level 1) petal\b/g, 'criterion'],
  [/\bfive-petal\b/g, 'five-criterion'],
  [/\bpetals\b/g, 'criteria'],
  [/\bPetals\b/g, 'Criteria'],
  [/\bpetal\b/g, 'criterion'],
  [/\bPetal\b/g, 'Criterion'],
  [/\bglyph\b/g, 'criteria'],
  [/\bGlyph\b/g, 'Criteria'],
  [/\bmodel rung\b/g, 'model'],
  [/\brungs\b/g, 'models'],
  [/\brung\b/g, 'model'],
  [/\bSystems without a row on the ladder\b/g, 'Systems we did not run'],
  [/\bLevel 1's\b/g, "the benchmark's"],
  [/\b(every|any) Level 1 model\b/gi, (_m: string, a: string) => `${a} benchmark model`],
  [/\ba Level 1 model configuration\b/g, 'a benchmark model configuration'],
  [/\bthe six Level 1 entry tests\b/g, 'the six entry tests'],
  [/\bone Level 1 prompt\b/g, 'one benchmark prompt'],
  [/\bAt Level 1\b/g, 'In this benchmark'],
  [/\bFor Level 1 inference provers\b/g, 'For benchmarked inference provers'],
  [/\bEvery Level 1 (v[\d.]+) figure\b/g, 'Every $1 benchmark figure'],
  [/(^|[.:] )Level 1\b/g, (_m: string, a: string) => `${a}This benchmark`],
  [/\bLevel 1\b/g, 'the benchmark'],
  [/\bterms used on the ladder\b/g, 'terms used in this benchmark'],
  [/\bThe verifiers on the ladder\b/g, 'The benchmarked verifiers'],
  [/\bappear on the ladder\b/g, 'appear'],
  [/\bto the ladder\b/g, 'to the benchmark'],
  [/\bbelow the ladder as not run\b/g, 'under Systems not run'],
  [/\bproof systems on the ladder\b/g, 'benchmarked proof systems'],
  [/\bEach system page\b/g, "Each prover's page"],
  [/\b([Oo])n each system page\b/g, "$1n each prover's page"],
  [/\bSystem pages\b/g, 'Prover pages'],
  [/\b([Oo])n system pages\b/g, '$1n prover pages'],
  [/\b(a|the|A|The) system page\b/g, "$1 prover's page"],
  /* "the level" names nothing on this site, and a row is a prover's card here */
  [/\bGetting a row\b/g, 'Getting a card'],
  [/\bContest a row\b/g, 'Contest a card'],
  [/\bOpen an issue naming the row\b/g, 'Open an issue naming the prover'],
  [/\bso the row cannot pass\b/g, 'so the prover cannot pass'],
  [/\bor the row has no recorded\b/g, 'or the prover has no recorded'],
  [/\b([Aa]) passed row\b/g, '$1 passed card'],
  [/\bWhen a row has\b/g, 'When a card has'],
  [/\bOtherwise the row (is listed|prints)\b/g, 'Otherwise the card $1'],
  [/\bwithout a row on\b/g, 'without a card on'],
  [/\bEach row pairs\b/g, 'Each card pairs'],
  [/\b([Tt])he level's\b/g, "$1he benchmark's"],
  [/\b([Tt])he level file's\b/g, "$1he benchmark file's"],
  [/\b([Tt])he level file\b/g, "$1he benchmark's file"],
  [/\bwhich (the|each) row states\b/g, 'which $1 card states'],
  [/\b([Tt])his row's\b/g, "$1his prover's"],
  [/\b([Tt])his row\b/g, '$1his prover'],
  [/\bthe row's (files|weights|proved)\b/g, "this prover's $1"],
  [/\bthe row (states|runs)\b/g, 'this prover $1'],
];

export function words(text: string | null | undefined): string {
  let t = String(text ?? '');
  for (const [re, to] of WORDS) t = typeof to === 'string' ? t.replace(re, to) : t.replace(re, to);
  return nb(t);
}

/* the same for markup the data holds: every text between tags, except inside code, pre and a link that leaves the site
   (a[target="_blank"]). The markup is the data's and the code's own (never a reader's): what comes out is SafeHtml,
   the only markup <Html> writes (lib/safe-html.ts). */
export function retireHtml(html: string | null | undefined): SafeHtml {
  const parts = String(html ?? '').split(/(<[^>]*>)/);
  const open: string[] = [];
  const out = parts
    .map((p, i) => {
      if (i % 2) {
        const m = /^<(\/?)([a-z0-9]+)([^>]*)>$/i.exec(p);
        if (m) {
          const [, close, tag = '', attrs = ''] = m;
          const t = tag.toLowerCase();
          const skip = t === 'code' || t === 'pre' || (t === 'a' && /target=["']?_blank/.test(attrs));
          if (close) {
            const at = open.lastIndexOf(t);
            if (at >= 0) open.splice(at);
          } else if (!/\/$/.test(attrs) && !['br', 'img', 'hr', 'input', 'meta', 'link', 'wbr'].includes(t)) {
            open.push(skip ? t : `-${t}`);
          }
        }
        return p;
      }
      const inside = open.some((t) => !t.startsWith('-'));
      return inside || !p ? p : words(p);
    })
    .join('');
  return SafeHtml.parse(out);
}
