/* Cost, the words and figures around its drawings: what the section covers, one-time work and one more proved reply in
   held GPU-seconds (STANDARD.md §4.2 #1 to #8, §4.6), the notes under the parts of a reply, time to check, proof size,
   and the lines one fold down: from which reply the one-time work is a set share of the total, and the
   device use during prove (#12). */

import { val } from '../../card/model';
import type { Figure } from '../../data/ip';
import { type Ctx, figureOf } from './ctx';
import { count, type Kind, num, plain, plural, span, vfig } from './figures';
import { fill } from './grading';

/* a setup run every session loads, with its held GPU-seconds */
export type Setup = { key: string; record: string; seconds: string };

export type CostView = {
  /* what the section covers, between its two words of the glossary (the second only with a row) */
  covers: string;
  ours: boolean;
  setups: { words: string; list: Setup[] } | null;
  /* under served: why serving has no figure, else the page's note */
  servedSub: string;
  routes: string | null;
  partsNote: string | null;
  verifyNote: string | null;
  sizeNote: string | null;
  /* §4.2 #14: the verifier inputs given once, outside proof size, each with its size */
  inputsNote: string | null;
  summary: string;
};
export function costView(c: Ctx): CostView {
  const { s, row, d, gpu } = c;
  const r = s.rungRef;
  const dc = d?.cost;
  const n = s.sessions.length;
  const bound = s.machine.gpus_bound?.[0];
  const tile = (k: string): string | null => dc?.tiles.find((x) => x.k === k)?.note || null;
  const setups = s.once.setups;
  const sp = row?.split;
  return {
    covers: `${n ? ` · ${plural(n, 'session')}` : ''}${bound ? ` · ${bound} × ${gpu}` : ''}${row ? ' · ' : ''}`,
    ours: !!row,
    setups: setups.length
      ? {
          words: `including ${setups.length === 1 ? '1 reused setup run' : `${count(setups.length)} reused setup runs`} `,
          list: setups.map((u) => ({ key: u.id, record: u.record, seconds: num(u.seconds, 'gpus') })),
        }
      : null,
    servedSub: val(r.serving.seconds) == null ? r.serving.cause || '' : dc?.served_note || '',
    routes: dc?.routes
      ? 'Generating and proving inside this system costs the total multiple; serving elsewhere and proving afterwards costs only the proving share (not benchmarked here).'
      : null,
    partsNote:
      dc && sp && sp.source === 'adapter' && sp.tolerance != null
        ? fill(dc.parts_note, { tolerance: plain(sp.tolerance * 100) })
        : null,
    verifyNote: tile('Verify time'),
    sizeNote: tile('Proof size'),
    inputsNote: inputsWords(row?.verifier_inputs ?? []),
    summary: dc?.summary || 'Held time, hardware and serving',
  };
}

/* §4.2 #14: the verifier inputs given once per model or commitment, each in MB as proof size is, its range over the
   sessions where they differ */
function inputsWords(list: readonly { name: string; bytes: readonly number[] }[]): string | null {
  if (!list.length) return null;
  const size = (b: readonly number[]): string => {
    const lo = num(Math.min(...b), 'mb');
    const hi = num(Math.max(...b), 'mb');
    return lo === hi ? `${lo} MB` : `${lo} to ${hi} MB`;
  };
  return `Given to the verifier once, outside it: ${list.map((x) => `${x.name} ${size(x.bytes)}`).join(', ')}.`;
}

/* one fold down, beside the record it rests on: from which reply the one-time work is at most the level's share of the
   total (§4.2 #8) */
export type Mark = { share: string; marks: string; record: string | null };
export function onceMark(c: Ctx): Mark | null {
  const { s, view } = c;
  const marks = val(s.once.mark_replies);
  const share = view.constants?.one_time_share;
  return marks != null && share != null
    ? {
        share: `at most ${plain(share * 100)} % of the total from `,
        marks: count(marks),
        record: figureOf(c, 'one_time_mark_replies')?.source ?? null,
      }
    : null;
}

/* device use during prove (§4.2 #12), each figure with its n and range, or none where the record holds none */
export type DeviceLine = { name: string; n: string; words: string };
export function deviceView(c: Ctx): { lines: DeviceLine[]; cpu: string | null } {
  const dv = c.s.device;
  const line = (name: string, o: Figure | null, kind: Kind, unit: string): DeviceLine[] => {
    const v = val(o);
    if (v == null) return [];
    const range = span(o, kind, { unit });
    return [{ name, n: num(v, kind), words: `${unit}${range ? ` · ${range}` : ''}` }];
  };
  return {
    lines: [
      ...line('GPU utilisation', dv.gpu_util_pct, 'pct', '%'),
      ...line('Peak GPU memory', dv.gpu_memory_mib, 'gb', 'GB'),
      ...line('CPU time a reply', dv.cpu_s_per_reply, 's', 'CPU-s'),
      ...line('CPUs busy', dv.cpus_busy, 's', 'CPUs'),
      ...line('Peak host memory', dv.host_memory_gib, 's', 'GiB'),
    ],
    cpu: dv.cpu_model,
  };
}

/* §3.1, §4.8: for a system whose reply writer ends a reply at the model's end tokens, the replies that ended early and
   the reply tokens proved over the counted sessions, each with n and its range a session; none for any other */
export type EndedLine = { name: string; n: string; words: string };
export function endedView(c: Ctx): EndedLine[] {
  const e = c.row?.ended_early;
  if (!e) return [];
  const line = (name: string, f: typeof e.replies, what: string): EndedLine[] => {
    const v = vfig(f);
    if (!v) return [];
    const bits = [v.n != null ? `n = ${v.n}` : '', v.range ? `${v.range} a session` : ''].filter(Boolean);
    return [{ name, n: v.num, words: `${what}${bits.length ? ` · ${bits.join(' · ')}` : ''}` }];
  };
  return [
    ...line('Ended early', e.replies, `replies, at an end token (${e.end_tokens.join(', ')})`),
    ...line('Tokens proved', e.tokens_proved, 'reply tokens'),
  ];
}

/* the fold of a prover the view holds no row for: where the card's record says its runs ran */
export function bareRan(c: Ctx): string {
  const m = c.s.machine;
  return `${(m.provider ?? []).join(', ')}, ${m.gpus_bound?.[0]} × ${c.gpu}; verifier on ${(m.verifier_cpus ?? [])[0]} CPUs`;
}
