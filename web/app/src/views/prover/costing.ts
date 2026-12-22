/* Cost, the words and figures around its drawings: the two ways to use the prover, each beside serving in held
   GPU-seconds (STANDARD.md §4.2 #1 to #6, §4.6), and the lines under Details: the setups a session reuses, the files the
   verifier is given once (#14), from which reply the one-time work is a set share of the total (#8), and the device use
   during prove (#12). */

import { val } from '../../card/model';
import type { Figure } from '../../data/ip';
import { type Ctx, figureOf } from './ctx';
import { count, type Kind, num, plain, plural, span, vfig } from './figures';

/* a setup run every session loads, with its held GPU-seconds */
export type Setup = { key: string; record: string; seconds: string };

/* one way to use the prover: what it does, its cost beside serving, and its bar to scale (shares of the width: the
   dearer of the two fills it). A tick stands on proving at each time serving fits in it, while they can be told apart */
export type Way = {
  part: 'proving' | 'total';
  lead: boolean;
  name: string;
  does: string;
  multiple: Figure | null;
  x: string | null;
  seconds: Figure | null;
  scale: { served: number; proving: number; writing: number; ticks: number[] } | null;
  note: string | null;
};
export type CostView = {
  model: string;
  ways: Way[];
  batch: { n: string; unit: string };
  /* over how many sessions, replies and GPUs the figures are means */
  taken: string;
};
const TICKS_UP_TO = 60;
/* a share of the width under which serving is less than a pixel or so: the page says it instead */
const THIN = 0.002;
const thin = (sc: Way['scale']): string =>
  sc && sc.served < THIN ? 'The serving bar is too thin to draw at this scale.' : '';
function scaleOf(served: number | null, proving: number | null, writing: number): Way['scale'] {
  if (served == null || proving == null) return null;
  const whole = Math.max(served, proving + writing);
  const n = writing ? 0 : proving / served;
  return {
    served: served / whole,
    proving: proving / whole,
    writing: writing / whole,
    ticks:
      n > 1 && n <= TICKS_UP_TO ? Array.from({ length: Math.ceil(n) - 1 }, (_, i) => ((i + 1) * served) / whole) : [],
  };
}
const xOf = (o: Figure | null): string | null => {
  const v = val(o);
  return v == null ? null : num(v, 'x');
};
export const modelName = (c: Ctx): string => c.s.rungRef.model.split(' ').slice(0, 3).join(' ');
export function costView(c: Ctx): CostView {
  const { s, row, gpu } = c;
  const served = val(s.rungRef.serving.seconds);
  const proving = val(s.proving_s);
  const writing = val(s.generation_s);
  const total = val(s.total_s);
  const n = s.sessions.length;
  const bound = s.machine.gpus_bound?.[0];
  const batch = s.replies_per_proof ?? 1;
  const r = row?.replies;
  const alone = scaleOf(served, proving, 0);
  const both = total == null || writing == null ? null : scaleOf(served, proving, writing);
  const replies = r ? `, ${count(r.accepted)} of ${count(r.asked)} replies accepted` : '';
  return {
    model: modelName(c),
    ways: [
      {
        part: 'proving',
        lead: true,
        name: 'Prove a reply from another engine',
        does: 'Prove',
        multiple: s.proving_x,
        x: xOf(s.proving_x),
        seconds: s.proving_s,
        scale: alone,
        note: thin(alone) || null,
      },
      {
        part: 'total',
        lead: false,
        name: `Or have ${s.name} generate the reply too`,
        does: 'Generate and prove',
        multiple: s.total_x,
        x: xOf(s.total_x),
        seconds: s.total_s,
        scale: both,
        note:
          writing == null || proving == null
            ? null
            : `Hatched: ${num(writing, 'gpus')} GPU-s to generate the reply. Solid: ${num(proving, 'gpus')} GPU-s to prove it. ${thin(both)}`.trim(),
      },
    ],
    batch: { n: count(batch), unit: batch === 1 ? 'reply' : 'replies' },
    taken: `Averages over ${plural(n, 'session')}${bound ? ` on ${bound} × ${gpu}` : ''}${replies}. `,
  };
}

/* one fold down: the setups every session loads, and the files the verifier is given once */
export function setupsOf(c: Ctx): Setup[] {
  return c.s.once.setups.map((u) => ({ key: u.id, record: u.record, seconds: num(u.seconds, 'gpus') }));
}
export const givenOnce = (c: Ctx): string | null => inputsWords(c.row?.verifier_inputs ?? []);

/* §4.2 #14: the verifier inputs given once per model or commitment, each in MB as proof size is, its range over the
   sessions where they differ */
function inputsWords(list: readonly { name: string; bytes: readonly number[] }[]): string | null {
  if (!list.length) return null;
  const size = (b: readonly number[]): string => {
    const lo = num(Math.min(...b), 'mb');
    const hi = num(Math.max(...b), 'mb');
    return lo === hi ? `${lo} MB` : `${lo} to ${hi} MB`;
  };
  return list.map((x) => `${x.name} ${size(x.bytes)}`).join(', ');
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
