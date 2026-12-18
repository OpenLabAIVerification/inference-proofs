/* Fidelity, one fold down: the proved copy, every control and this prover in one table (highest agreement first), the
   original weights, the engines and the prompts. */
import type { TtFigure } from '../../data/prover';
import { intervalWords } from './agreement';
import type { Ctx } from './ctx';
import { count, plain, plural, short, sig } from './figures';
import { copyCode, copyName, copyTerm, ENGINE } from './names';
import { type PWords, pWords } from './scale';

/* a KL figure: its value, or none */
export type Kl = string | null;
const klOf = (k: { value?: number | null | undefined } | null | undefined): Kl =>
  k && k.value != null ? sig(k.value) : null;
/* top-token agreement: the share of positions */
export type Agree = { pct: string } | null;

export type CopyRow = {
  kind: 'copy';
  key: string;
  name: string;
  code: string | null;
  term: string;
  what: string;
  bar: boolean;
  agree: Agree;
  prefix: string | null;
  kl: Kl;
  fixed: Kl;
};
export type MeRow = {
  kind: 'me';
  key: 'me';
  name: string;
  agree: Agree;
  prefix: string | null;
  kl: Kl;
  fixed: Kl;
  notes: { key: string; label: string; words: string | null; p: { before: string; p: PWords | null } | null }[];
  words: string;
  run: { path: string; name: string } | null;
};
export type Proved = {
  record: string;
  proved: string;
  words: string;
  /* null: the workload record states no width for the proved weights */
  source: string | null;
  basis: string;
  format: { words: string; quotes: { url: string; text: string }[] } | null;
  /* the width's scope read from the publisher's words, with its quotes (AGENTS.md rule 9) */
  readAs: ReadAsView | null;
};
export type ReadAsView = { words: string; quotes: { url: string; text: string }[] };
/* "read as" and what we read, then the publisher's words it rests on */
export const readAsView = (r: { what: string; quotes: { text: string; source: string }[] } | null | undefined) =>
  r ? { words: ` Read as ${r.what}, from: `, quotes: r.quotes.map((q) => ({ url: q.source, text: q.text })) } : null;

export type CopiesView = {
  proved: Proved | null;
  /* the table: a sixth column for KL on fixed texts when a quantized copy has one */
  six: boolean;
  rows: (CopyRow | MeRow)[];
  original: { href: string; repo: string; words: string } | null;
  engines: string | null;
  prompts: string | null;
  record: string | null;
};

/* how a width was read: stated by the publisher, computed from the format it states (a source at the pin), or computed
   from the workload's files */
function basisWords(basis: string | null | undefined, source: string | null | undefined): string {
  if (basis === 'stated') return 'as the publisher states it';
  return source?.startsWith('https://') ? 'computed from the format the publisher states' : 'computed from its files';
}

function provedOf(c: Ctx): Proved | null {
  const pr = c.row?.precision;
  if (!pr) return null;
  const nf = pr.number_format;
  const cap = (t: string): string => t.replace(/_/g, '-').replace(/^./, (x) => x.toUpperCase());
  return {
    record: pr.record,
    proved: pr.proved,
    words:
      pr.bits == null
        ? ''
        : `${pr.proved_words ? ` (${pr.proved_words})` : ''}, ${plain(pr.bits)} bits per weight${pr.bits_covers === 'all' ? ' and activation' : ''}, `,
    source: pr.bits == null ? null : (pr.bits_source ?? null),
    /* a width the publisher states is sourced to the pin; one the format fixes is computed from the format the
       publisher states, or from the workload's files (STANDARD.md §4.2 #20) */
    basis: basisWords(pr.bits_basis, pr.bits_source),
    format: nf
      ? {
          words: ` ${cap(nf.weights.value)} weights, ${nf.activations.value.replace(/_/g, '-')} activations, as the publisher states: `,
          quotes: [...new Map(nf.weights.quotes.concat(nf.activations.quotes).map((q) => [q.url, q])).values()],
        }
      : null,
    readAs: pr.bits == null ? null : readAsView(pr.bits_read_as),
  };
}

function meRow(c: Ctx, me: TtFigure & { percent: number }): MeRow {
  const { s, row, vr, view } = c;
  const TT = vr?.top_token;
  const rf = row?.fidelity ?? {};
  const pi = me.percent_interval;
  const notes: MeRow['notes'] = [];
  if (pi)
    notes.push({
      key: 'tta',
      label: 'Top-token agreement',
      words: ` ${intervalWords(sig(pi[0] ?? 0), sig(pi[1] ?? 0))}`,
      p: null,
    });
  /* §4.8, §7.4: the loop share and the agreement over all positions, the figure's details */
  if (me.loop_percent != null && me.all_percent != null && TT?.ngram != null)
    notes.push({
      key: 'loop',
      label: 'Loop positions',
      words: ` ${sig(me.loop_percent)} % of positions end a run of ${TT.ngram} tokens seen earlier in the reply and are not counted; over all positions, agreement is ${sig(me.all_percent)} %`,
      p: null,
    });
  if (rf.p_above_bar != null) {
    /* §7.3: the row's replies against the bar's, paired by prompt; an exact count up to fidelity_exact_up_to
       replies, drawn above */
    const exact = rf.n != null && rf.n <= (view.constants?.fidelity_exact_up_to ?? 0);
    notes.push({
      key: 'check',
      label: 'Fidelity check',
      words: null,
      p: {
        before: ` n = ${count(rf.n ?? 0)} replies · above the bar: `,
        p: pWords(
          rf.p_above_bar,
          { n: rf.n, method: exact ? 'exact' : 'monte-carlo' },
          view.constants?.fidelity_resamples,
        ),
      },
    });
  }
  const newest = TT?.records?.at(-1);
  return {
    kind: 'me',
    key: 'me',
    name: s.name,
    agree: agreeOf(me),
    prefix: row?.matched_leading_tokens ? sig(row.matched_leading_tokens.mean_prefix) : null,
    kl: klOf(row?.kl),
    /* KL on fixed texts is measured on a copy's own file; no row file is scored (§7.5) */
    fixed: null,
    notes,
    words: `${s.name}’s top-token agreement: ${TT?.label ?? ''}, scored by the reference on ${s.name}’s proved replies.${row?.kl?.note ? ` KL divergence: ${row.kl.note}.` : ''}`,
    run: TT?.path && newest ? { path: `${TT.path}/${newest}`, name: newest } : null,
  };
}
const agreeOf = (x: { percent?: number | null | undefined }): Agree =>
  x.percent == null ? null : { pct: sig(x.percent) };

export function copiesView(c: Ctx): CopiesView | null {
  const { s, ip, row, vr, view } = c;
  if (!row || !vr) return null;
  const TT = vr.top_token;
  const controls = vr.fidelity?.controls ?? [];
  const stored = TT?.rows?.[s.id];
  const me = stored && stored.percent != null ? { ...stored, percent: stored.percent } : null;
  const bar = vr.fidelity?.bar?.control;
  const fixedOf = (id: string): Kl => klOf(controls.find((x) => x.id === id)?.kl);
  const prefixOf = (id: string): string | null => {
    const p = controls.find((x) => x.id === id)?.mean_prefix;
    return p != null ? sig(p) : null;
  };
  const six = controls.some((x) => x.kl && x.kl.value != null && /^q\d/.test(x.id));
  /* every control, honest and damaged: the rung's scale (§7.4) */
  const rows: { v: number; row: CopyRow | MeRow }[] = (TT?.controls ?? [])
    .filter((x) => x.percent != null)
    .map((x): { v: number; row: CopyRow } => ({
      v: x.percent ?? 0,
      row: {
        kind: 'copy',
        key: x.id,
        name: copyName(x.id),
        code: copyCode(x.id),
        term: copyTerm(x.id),
        what: x.kind,
        bar: x.id === bar,
        agree: agreeOf(x),
        prefix: prefixOf(x.id),
        /* the teacher-forced KL is a row's detail (§7.5); a copy's KL is on fixed texts */
        kl: null,
        fixed: fixedOf(x.id),
      },
    }));
  if (me) rows.push({ v: me.percent, row: meRow(c, me) });
  rows.sort((a, b) => b.v - a.v);
  const o = vr.original;
  const own = TT?.reference?.percent;
  const runs = vr.fidelity?.runs ?? [];
  const K = view.corpus;
  return {
    proved: provedOf(c),
    six,
    rows: rows.map((x) => x.row),
    original: o
      ? {
          href: `https://huggingface.co/${o.repo}/tree/${o.revision}`,
          repo: o.repo,
          words: ` at ${short(o.revision)}${/16$/.test(o.dtype || '') ? ' (16-bit)' : ''}.${o.publisher_repo && o.publisher_repo.split('/')[0] !== o.repo.split('/')[0] ? ` A Hugging Face Hub mirror, not ${vr.publisher}’s own repository.` : ''}${own != null ? ` Scored on its own replies, the original engine agrees with them at ${sig(own)} % of fresh positions, the ceiling.` : ''}`,
        }
      : null,
    engines: runs.length
      ? runs
          .map((u) => engineWords(u, runs.length))
          .join('; ')
          .replace(/^t/, 'T')
      : null,
    prompts: K
      ? `${count(ip.request.prompt_tokens)}-token excerpts from ${plural(K.texts, 'text')} hosted on ${(K.hosts ?? []).join(', ')} (${(K.licences ?? []).join(', ')}), with no chat template`
      : null,
    record: TT?.record ?? null,
  };
}
type Run = NonNullable<NonNullable<NonNullable<Ctx['vr']>['fidelity']>['runs']>[number];
function engineWords(u: Run, n: number): string {
  const what = u.part
    ? 'the quantized controls'
    : `the original model${n > 1 ? ' and co-run controls' : ' and the controls'}`;
  return `${what} in ${ENGINE[u.engine] || u.engine}${atOnce(u)}`;
}
function atOnce(u: Run): string {
  if ((u.slots ?? 0) > 1) return ` (${u.slots} requests at a time)`;
  return u.engine === 'llama.cpp' ? ' (one request at a time)' : ', all prompts in one batch';
}
