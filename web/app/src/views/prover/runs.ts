/* Sessions: one row a counted session (its slot, its run and the run's files, its one-time work and its cost a reply in
   held GPU-seconds, its multiple, then its generation part, STANDARD.md §4.6, §5.1), and the sessions not counted: incomplete,
   or at another prover identity (archived). */
import type { Ctx } from './ctx';
import { count, num } from './figures';
import { runName } from './names';

/* a column of the table: its name, its word of the glossary, its unit */
export type Col = { name: string; term: string; unit: string };
export type Cell = { col: string; unit: string; n: string | null };
export type SessionRow = {
  key: string;
  slot: number | null;
  run: string;
  /* the run's record, manifest and log, when the board holds the release's results */
  files: { record: string; manifest: string; log: string } | null;
  cells: Cell[];
};
export type SessionsView =
  | { kind: 'none' }
  | {
      kind: 'list';
      counted: string;
      setups: { words: string; list: { key: string; record: string; seconds: string }[] } | null;
      cols: Col[];
      rows: SessionRow[];
      kept: { words: string; runs: { key: string; what: string; run: string; cause: string }[] } | null;
    };

const KEPT = [
  ['incomplete_sessions', 'incomplete'],
  ['archived_sessions', 'archived'],
] as const;

export function sessionsView(c: Ctx): SessionsView {
  const { s, row, view } = c;
  const list = s.sessions;
  if (!list.length) return { kind: 'none' };
  type X = (typeof list)[number];
  const n = (v: number | null): string | null => (v == null ? null : num(v, 'gpus'));
  const cols: (Col & { get: (x: X) => string | null })[] = [
    { name: 'One-time work', term: 'one-time work', unit: 'GPU-s', get: (x) => n(x.one_time_s) },
    { name: 'Further reply', term: 'further reply', unit: 'GPU-s/reply', get: (x) => n(x.held_s_per_reply) },
    {
      name: 'Cost vs serving',
      term: 'cost vs serving',
      unit: '×',
      get: (x) => (x.total_x == null ? null : num(x.total_x, 'x')),
    },
    { name: 'Generation', term: 'generation', unit: 'GPU-s/reply', get: (x) => n(x.generation_s_per_reply) },
  ];
  const base = row ? `results/${view.release?.id}/${s.id}/` : null;
  const setups = s.once.setups;
  const kept = KEPT.flatMap(([k, what]) =>
    (row?.[k] ?? []).map((x) => ({
      key: `${what}:${x.run_id ?? ''}`,
      what,
      run: ` ${x.run_id ?? ''} `,
      cause: x.cause ?? '',
    })),
  );
  return {
    kind: 'list',
    counted: `${count(list.length)} counted`,
    setups: setups.length
      ? {
          words: ` · ${setups.length === 1 ? '1 reused setup run' : `${count(setups.length)} reused setup runs`} `,
          list: setups.map((u) => ({ key: u.id, record: u.record, seconds: num(u.seconds, 'gpus') })),
        }
      : null,
    cols: cols.map(({ name, term, unit }) => ({ name, term, unit })),
    rows: list.map((x) => {
      const run = runName(String(x.run_id));
      return {
        key: `${x.slot}:${x.run_id}`,
        slot: x.slot,
        run,
        files: base
          ? {
              record: `${base}${x.run_id}/run.json`,
              manifest: `${base}${x.run_id}/manifest.json`,
              log: `${base}${x.run_id}/logs/harness.jsonl`,
            }
          : null,
        cells: cols.map((col) => ({ col: col.name, unit: col.unit, n: col.get(x) })),
      };
    }),
    kept: kept.length
      ? {
          words: `not counted: ${KEPT.map(([k, what]) => [what, (row?.[k] ?? []).length] as const)
            .filter(([, k]) => k > 0)
            .map(([what, k]) => `${k} ${what}`)
            .join(' · ')}`,
          runs: kept,
        }
      : null,
  };
}
