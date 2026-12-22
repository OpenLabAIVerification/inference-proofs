/* Checks: one row a check (its state, its cause, its record); one fold down, every record and trial: what ran, the
   trials kept outside the counted suite, one link a file. A check's note names runs and controls: it stands in the
   fold, beside the records it speaks of; without a record to fold, it stays in the row. */
import { slug } from '../../app/addr';
import type { Check } from '../../data/ip';
import { cap } from '../../lib/text';
import type { Ctx } from './ctx';
import { CAUSE, count, plural } from './figures';
import { checkName, evName, noteOf, runDir, runName, spell, TRIAL } from './names';

export type CheckRow = {
  c: Check;
  name: string;
  cause: { slug: string; words: string } | null;
  note: string | null;
  /* the record of its evidence, or null for none; absent when the board holds no row */
  evidence: { path: string; name: string; label: string } | null;
};
export type Kept = { key: string; words: string; record: string; label: string };
export type File = { key: string; path: string; label: string; text: string };
export type CheckFold = {
  id: string;
  name: string;
  notes: { n: number; text: string }[];
  ran: string | null;
  kept: Kept[];
  files: File[];
};
export type ChecksView = {
  rows: CheckRow[];
  /* a column of causes when any check has one (or a note, without a row) */
  causes: boolean;
  fold: { items: CheckFold[]; summary: string; record: string | null } | null;
};

/* a counted trial of a check, as the row holds it */
type Trial = NonNullable<NonNullable<NonNullable<Ctx['row']>['checks']>[number]['trials']>[number];
/* what a counted trial did, with its numbers */
const ranWords = (t: Trial): string | null => {
  const w = TRIAL[t.control + (t.position ? `:${t.position}` : '')];
  if (!w) return null;
  const inputs = t.inputs === 1 ? 'the same input each time' : 'a new input each time';
  const end = t.no_proof
    ? `and in ${count(t.no_proof)} the prover stopped without producing a proof`
    : `${count(t.refused ?? 0)} rejected by the verifier`;
  return `${w}: ${plural(t.trials, 'trial')}, ${inputs}, ${end}`;
};

/* the files of a check's evidence: one a file, the controls of one file counted */
function filesOf(x: Check, evidence: readonly string[]): File[] {
  const files: { file: string; path: string; n: number }[] = [];
  for (const p of evidence) {
    const file = String(p).split('#')[0] ?? '';
    const f = files.find((y) => y.file === file);
    if (f) f.n++;
    else files.push({ file, path: p, n: 1 });
  }
  return files.map((f) => {
    const dir = runDir(f.file);
    const at = dir ? runName(dir) : null;
    const what = /controls\.json/.test(f.file) ? '1 control' : evName(f.file);
    const text = `${at ? `${at}: ` : ''}${f.n > 1 ? plural(f.n, 'control') : what}`;
    /* the name heard starts with the words seen */
    return { key: f.file, path: f.n > 1 ? f.file : f.path, label: `${text}, ${checkName(x)}`, text };
  });
}

export function checksView(c: Ctx): ChecksView {
  const { s, row, d } = c;
  const vc = (id: string) => row?.checks?.find((x) => x.id === id) ?? null;
  const rows = s.checks.map((x): CheckRow => {
    const ev = vc(x.id)?.evidence?.[0];
    return {
      c: x,
      name: checkName(x),
      cause: x.cause ? { slug: `cause-${slug(x.cause)}`, words: CAUSE[x.cause] ?? x.cause } : null,
      note: !row && x.note ? noteOf(x.note) : null,
      evidence: ev ? { path: ev, name: evName(ev), label: `${evName(ev)}, ${checkName(x)}` } : null,
    };
  });
  if (!row) return { rows, causes: s.checks.some((x) => x.cause || x.note), fold: null };
  const items = s.checks.map((x): CheckFold => {
    const v = vc(x.id);
    const ran = (v?.trials ?? []).map(ranWords).filter((t): t is string => t != null);
    const kept = (row.trials_kept ?? [])
      .filter((t) => t.place === x.id)
      .map((t): Kept => {
        const w = d?.checks?.kept[t.id];
        const counted = t.counted && t.counted !== t.honest ? ` (${count(t.counted)} from counted sessions)` : '';
        const changed = w
          ? ` ${w.what}: ${count(t.changed_rejected)} of ${count(t.changed)} refused.${w.note ? ` ${w.note}` : ''}`
          : ` ${count(t.changed_rejected)} of ${count(t.changed)} changed inputs refused.`;
        return {
          key: t.id,
          words: ` The verifier accepted ${count(t.accepted)} of ${plural(t.honest, 'honest proof')}${counted}.${changed} `,
          record: t.record,
          label: `trial record: ${w ? w.what : t.id}`,
        };
      });
    return {
      id: x.id,
      name: checkName(x),
      notes: (x.note ? noteOf(x.note).split('; ') : []).map((t, i) => ({ n: i, text: spell(t) })),
      ran: ran.length ? ` ${ran.map(cap).join('. ')}.` : null,
      kept,
      files: filesOf(x, v?.evidence ?? []),
    };
  });
  const records = items.reduce((a, x) => a + x.files.length, 0);
  return {
    rows,
    causes: s.checks.some((x) => x.cause),
    fold: { items, summary: `Records and trials (${plural(records, 'record')})`, record: row.record ?? null },
  };
}
