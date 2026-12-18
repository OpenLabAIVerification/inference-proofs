/* Fidelity: the share of same tokens, this prover among the quantized copies, on one scale; the cells (the proved copy,
   the Fidelity check with this prover's share and the bar's, KL to the original weights). The share is printed as the
   card prints it: one decimal (the fold's table keeps the stored digits). */
import { pct as pctFig } from '../../lib/format';
import type { Ctx } from './ctx';
import { count, plain, stateOf, vfig } from './figures';
import { copyTerm } from './names';
import { type PctScale, pctScale } from './scale';

const pct = (v: number): string => pctFig(v).replace(/\s*%$/, '');
/* the interval of a share, the 95 % bootstrap interval of STANDARD.md §7.4: '95 % interval 81.2 to 84.0 %' */
export const intervalWords = (lo: string, hi: string): string => `95 % interval ${lo} to ${hi} %`;

/* a row of the plot: a copy (its name leads to its word of the glossary) or this prover */
export type FidRow = { key: string; name: string; v: string; at: number; me: boolean; term: string | null };
export type FidPlot = {
  /* the scale and its rows, or null when no share is stored for this model */
  scale: PctScale | null;
  rows: FidRow[];
  /* this prover has no share: its row says so (with why, when no share is stored at all) */
  nil: boolean;
};
export type FidelityView = {
  plot: FidPlot;
  n: string | null;
  interval: string | null;
  cells: {
    proved: string;
    check: { word: string; ink: string; me: string | null; bar: string | null };
    kl: { n: string; unit: string; count: number | null | undefined; note: string | null } | null;
  };
  summary: string;
};

function plotOf(c: Ctx): FidPlot {
  const { s } = c;
  const f = s.fidelity;
  const copies = s.rungRef.fidelity_copies.flatMap((x) => {
    const m = /^q(\d+)_/.exec(x.id);
    return m && x.percent != null ? [{ key: x.id, name: `${m[1]}-bit copy`, v: x.percent, me: false }] : [];
  });
  const list = [...copies, ...(f.percent != null ? [{ key: 'me', name: s.name, v: f.percent, me: true }] : [])].sort(
    (a, b) => b.v - a.v,
  );
  if (!list.length) return { scale: null, rows: [], nil: true };
  const scale = pctScale(list.map((x) => x.v));
  return {
    scale,
    rows: list.map((x) => ({
      key: x.key,
      name: x.name,
      v: pct(x.v),
      at: scale.at(x.v),
      me: x.me,
      term: x.me ? null : copyTerm(x.key),
    })),
    nil: f.percent == null,
  };
}

export function fidelityView(c: Ctx): FidelityView {
  const { s, d, row, vr } = c;
  const f = s.fidelity;
  const st = stateOf(s.checks.find((x) => x.id === 'fidelity')?.state);
  const pr = row?.precision;
  /* §7.3: the check tests the row's top-token agreement against the bar's, in the same unit */
  const bar = vr?.fidelity?.bar?.percent ?? null;
  const nf = pr?.number_format;
  /* §7.5: the KL the system's own code gives, where it gives one */
  const klv = vfig(row?.kl);
  const iv = f.interval;
  return {
    plot: plotOf(c),
    n: f.n ? count(f.n) : null,
    interval: iv ? intervalWords(pct(iv[0] ?? 0), pct(iv[1] ?? 0)) : null,
    cells: {
      proved:
        pr && nf
          ? `${pr.bits == null ? '' : `${plain(pr.bits)}-bit `}${nf.weights.value.replace(/_/g, '-')} weights, ${nf.activations.value.replace(/_/g, '-')} activations`
          : `${plain(s.proved_copy.bits ?? 0)} bits per weight, ${s.proved_copy.words}`,
      check: {
        word: st[0],
        ink: `is-${st[1]}`,
        me: f.percent == null ? null : pct(f.percent),
        bar: bar == null ? null : pct(bar),
      },
      kl: klv ? { n: klv.num, unit: klv.unit, count: klv.n, note: row?.kl?.note ?? null } : null,
    },
    summary: d?.fidelity?.summary || 'Reference copies, tests, and sources',
  };
}
