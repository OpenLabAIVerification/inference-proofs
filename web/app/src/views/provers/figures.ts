/* A model's page of figures, read from the board: serving one reply in held GPU-seconds (STANDARD.md §4.2 #9,
   §4.6), the replies served at once, and the share of same tokens of its standard copies beside the provers run on
   it. */
import type { Board, BoardSystem } from '../../app/board';
import { copies } from '../../card';
import { val } from '../../card/model';
import type { Rung } from '../../data/ip';
import { fmt, params } from '../../lib/format';

export type Serving =
  /* no figure: the reason the board gives */
  | { kind: 'none'; cause: string }
  /* one reply's cost in held GPU-seconds */
  | { kind: 'one'; held: string };
export type FidRow = { key: string; name: string; pct: number; s: BoardSystem | null };
export type Tick = { v: number; at: 'start' | 'mid' | 'end'; left: string; text: string };
export type Figures = {
  meta: string;
  serving: Serving;
  ladder: { concurrency: number; rps: number | null; f: number; on: boolean }[];
  ladderOn: string;
  /* the share of same tokens: the scale starts at lo % (60 % or lower) */
  fid: { title: string; lo: number; rows: FidRow[]; ticks: Tick[]; none: string | null } | null;
};

export function figures(B: Board, r: Rung): Figures {
  const sv = r.serving;
  const held = val(sv.seconds);
  const serving: Serving =
    held == null ? { kind: 'none', cause: sv.cause || 'not measured' } : { kind: 'one', held: fmt.gpus(held) };
  const rates = sv.ladder.flatMap((l) => (l.replies_per_gpu_s == null ? [] : [l.replies_per_gpu_s]));
  const mx = rates.length ? Math.max(...rates) : 1;
  const cps = copies(r);
  const provs = r.systems
    .map((s) => B.system(s.id))
    .filter((s): s is BoardSystem => s?.fidelity.percent != null)
    .map((s) => ({ key: `p-${s.id}`, name: s.name, pct: s.fidelity.percent ?? 0, s }));
  const rows = [...cps.map((c) => ({ key: `c-${c.name}`, name: c.name, pct: c.percent, s: null })), ...provs].sort(
    (a, b) => b.pct - a.pct,
  );
  const lo = rows.length ? Math.min(60, Math.floor(Math.min(...rows.map((x) => x.pct)) / 10) * 10) : 60;
  const ticks: Tick[] = [];
  for (let v = lo; v <= 100; v += 10) ticks.push({ v, at: 'mid', left: fidAt(lo, v), text: `${v} %` });
  const t0 = ticks[0];
  const tn = ticks[ticks.length - 1];
  if (t0) t0.at = 'start';
  if (tn && tn !== t0) tn.at = 'end';
  const nof = r.systems.filter((s) => s.fidelity.percent == null);
  return {
    meta: `${r.publisher || ''}, ${params(r.parameters_total)} parameters${r.parameters_active && r.parameters_active !== r.parameters_total ? `, ${params(r.parameters_active)} active` : ''}`,
    serving,
    ladder: sv.ladder.map((l) => ({
      concurrency: l.concurrency,
      rps: l.replies_per_gpu_s,
      f: (l.replies_per_gpu_s ?? 0) / mx,
      on: l.concurrency === sv.concurrency,
    })),
    ladderOn: `Replies per GPU-second${sv.gpus ? ` on ${sv.gpus} × ${sv.gpu_model}` : ''}`,
    fid: rows.length
      ? {
          title: 'Token match vs. original',
          lo,
          rows,
          ticks,
          none: nof.length ? `Not measured: ${nof.map((s) => s.name).join(', ')}` : null,
        }
      : null,
  };
}
/* a share's place on the scale from lo % to 100 %, as a length across its track */
export const fidAt = (lo: number, v: number): string => `${(((v - lo) / (100 - lo)) * 100).toFixed(2)}%`;
