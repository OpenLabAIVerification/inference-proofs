/* Cost, one fold down: how the figures were taken (the serving run, the proving sessions and their held seconds, the
   split, the verifier's host, the files of a proof, where it ran), the replies served at
   once, and each figure's record with its labels (STANDARD.md §4.6, §12). */

import { val } from '../../card/model';
import { fmt } from '../../lib/format';
import type { Ctx } from './ctx';
import { count, plain, plural, short, sig, span, vfig, vunit } from './figures';
import { runName } from './names';

const first = <V>(a: readonly V[] | null | undefined): V | undefined => (a ?? [])[0];
const ENGINE_NAME: Readonly<Record<string, string>> = { vllm: 'vLLM' };

/* the serving run: the release, the engine, the GPUs and the load, and its run record */
export type Serving = { words: string; run: { path: string; name: string } | null };
function serving(c: Ctx): Serving | null {
  const { vr, view } = c;
  const b = vr?.baseline ?? {};
  if (!b.release) return null;
  const eng = view.engine;
  const C = view.constants ?? {};
  const engine = eng ? `, ${ENGINE_NAME[eng.name] ?? eng.name} ${eng.version}` : '';
  return {
    words: `${b.release.publisher}’s ${b.release.precision} release${engine}, ${b.gpus} × ${b.gpu}, full load at ${count(b.concurrency ?? 0)} concurrent requests${C.timed_batches ? ` · n = ${C.timed_batches} timed batches` : ''}${b.run_id ? ', 1 run (' : ''}`,
    run: b.run_id
      ? { path: `results/${view.release?.id}/ref-serve/${b.run_id}/run.json`, name: runName(b.run_id) }
      : null,
  };
}
/* the proving sessions: the GPUs rented and held, the sessions on each side of the word of the glossary, and the held
   GPU-seconds a reply (§4.6: the held hardware is what is counted) */
function proving(c: Ctx): { before: string; after: string } | null {
  const { row, vr, gpu, s } = c;
  const m = row?.machine ?? {};
  const vis = first(m.gpus_visible);
  const bound = first(m.gpus_bound);
  if (bound == null) return null;
  const gpus =
    vis != null && vis !== bound ? `${vis} × ${gpu} rented, ${bound} held and counted` : `${bound} × ${gpu} held`;
  const held = val(s.total_s);
  const per = held == null ? '' : ` · ${fmt.gpus(held)} held a reply (${span(s.total_s, 'gpus')})`;
  return {
    before: `${gpus}, ${m.sessions} `,
    after: ` of ${count(vr?.requests_per_session ?? 0)} replies${per}`,
  };
}
/* where generation was split from proving (§4.3) */
function split(c: Ctx): string {
  const sp = c.row?.split ?? {};
  if (sp.source === 'marks') return 'generation from the system’s own generation marks';
  if (sp.source !== 'adapter') return '';
  const sessions = sp.sessions ?? [];
  const within = sp.tolerance != null ? `, within ${plain(sp.tolerance * 100)} %` : '';
  const sums = sessions.length
    ? `; its phases sum to ${sessions.map((x) => `${sig(x.phases_seconds)} s of ${sig(x.prove_call_seconds)} s`).join(', ')} of the timed prove call${within}`
    : '';
  return `generation as the adapter reports it${sp.phase ? ` (its ${sp.phase} phase)` : ''}${sums}`;
}
/* the fixed work of the prover's start (§4.3): the phases the adapter reports, moved from a further reply to the
   one-time work where each session's phases sum to its timed prove call; else what keeps it in the further reply */
function fixed(c: Ctx): string {
  const fx = c.row?.fixed ?? {};
  const names = fx.phases ?? [];
  if (!names.length) return '';
  const phases = `its ${names.join(' and ')} phase${names.length > 1 ? 's' : ''}`;
  if (fx.source !== 'adapter')
    return fx.cause ? `the prover’s start, ${phases}, left in the further reply: ${fx.cause}` : '';
  const sessions = fx.sessions ?? [];
  const within = fx.tolerance != null ? `, within ${plain(fx.tolerance * 100)} %` : '';
  const sums = sessions.length
    ? `; its phases sum to ${sessions.map((x) => `${sig(x.phases_seconds)} s of ${sig(x.prove_call_seconds)} s`).join(', ')} of the timed prove call${within}`
    : '';
  const kept = fx.cause ? `; left in the further reply for ${fx.cause}` : '';
  return `the prover’s start as the adapter reports it (${phases}), moved to the one-time work${sums}${kept}`;
}
/* the replies accepted, of those asked, where the verifier did not accept them all (§5.1): each session's count, and
   each reply not accepted with the verifier's exit code and last line; nothing where every reply was accepted */
function accepted(c: Ctx): string {
  const r = c.row?.replies;
  if (!r || r.accepted === r.asked) return '';
  const groups = new Map<string, { slot: number | null | undefined; at: number[]; code: string; line: string }>();
  for (const x of r.not_accepted) {
    const code = x.exit_code == null ? '' : `, the verifier’s exit ${x.exit_code}`;
    const line = x.last_line ? `: “${x.last_line}”` : '';
    const key = `${x.slot}|${code}|${line}`;
    const g = groups.get(key) ?? { slot: x.slot, at: [], code, line };
    g.at.push(x.request_index);
    groups.set(key, g);
  }
  const why = [...groups.values()]
    .map(
      (g) =>
        `slot ${g.slot ?? '?'}, ${g.at.length > 1 ? 'requests' : 'request'} ${g.at.join(' and ')}${g.code}${g.line}`,
    )
    .join('; ');
  const each = r.sessions.map((x) => count(x.accepted)).join(', ');
  return `${count(r.accepted)} of ${count(r.asked)} replies (${each} a session); not accepted, in no figure: ${why}`;
}
/* where the verifier ran, against the prover's host */
const HOST: Readonly<Record<string, string>> = {
  same_as_prover: ', the prover’s host',
  separate: ', a host apart from the prover',
};
/* the program that verifies, where it ran and how long it took */
function verifying(c: Ctx): { program: string; words: string } | null {
  const { s, row } = c;
  const st = row?.statement ?? {};
  const m = row?.machine ?? {};
  if (!st.program) return null;
  const cpus = first(m.verifier_cpus);
  const untimed = st.untimed ?? [];
  const host = first(m.verifier_host);
  return {
    program: st.program,
    words: [
      cpus ? ` on ${cpus} CPUs of an ${first(m.verifier_cpu_model) ?? first(m.cpu_model)}` : '',
      HOST[host ?? ''] ?? '',
      first(m.verify_gpu_visible) === false ? ', no GPU visible' : '',
      val(s.verify_s) != null ? ` · ${span(s.verify_s, 's')}, the sessions’ means` : '',
      untimed.length ? ` · ${untimed.join(', ').replace(/^t/, 'T')}: not timed in the sessions` : '',
    ].join(''),
  };
}
/* the files a proof is released as */
function size(c: Ctx): { words: string; files: string } | null {
  const parts = c.row?.statement?.proof_parts ?? [];
  if (!parts.length) return null;
  return {
    words: `total size of the ${plural(
      parts.reduce((a, p) => a + p.count, 0),
      'file',
    )} in each proof, as written: `,
    files: parts.map((p) => `${p.count > 1 ? `${p.count} × ` : ''}${p.kind}`).join(', '),
  };
}
/* where it ran: the providers, the image and the two commits */
function ran(
  c: Ctx,
): { providers: string; image: string | null; harness: string | null; adapter: string | null } | null {
  const m = c.row?.machine ?? {};
  if (!(m.provider ?? []).length) return null;
  const img = first(m.image);
  const sha = img ? /([^/@]+)@sha256:(\w{8})/.exec(img) : null;
  return {
    providers: (m.provider ?? []).join(', '),
    image: sha ? `${sha[1]}@sha256:${sha[2]}` : null,
    harness: first(m.harness_commit) ?? null,
    adapter: first(m.adapter_commit) ?? null,
  };
}

export type Conditions = {
  serving: Serving | null;
  proving: { before: string; after: string } | null;
  split: string;
  fixed: string;
  accepted: string;
  /* writing: the page's words (markup) on what generates */
  writing: string | null;
  verifying: { program: string; words: string } | null;
  size: { words: string; files: string } | null;
  ran: ReturnType<typeof ran>;
};
export function conditions(c: Ctx): Conditions {
  const { d } = c;
  return {
    serving: serving(c),
    proving: proving(c),
    split: split(c),
    fixed: fixed(c),
    accepted: accepted(c),
    writing: d?.cost?.generation || null,
    verifying: verifying(c),
    size: size(c),
    ran: ran(c),
  };
}
export const commitWords = (x: string): string => short(x, 8);

/* ---------------- replies served at once, one row a load ---------------- */
export type Load = { key: number; n: string; full: boolean; rate: string; w: number };
export function ladder(c: Ctx): { head: string; loads: Load[] } | null {
  const L = c.s.rungRef.serving.ladder;
  if (!L.length) return null;
  const max = Math.max(...L.flatMap((l) => (l.replies_per_gpu_s == null ? [] : [l.replies_per_gpu_s])));
  const full = c.s.rungRef.serving.concurrency;
  return {
    head: `Serving throughput curve (${plural(L.length, 'concurrency level')})`,
    loads: L.map((l) => ({
      key: l.concurrency,
      n: `${count(l.concurrency)}${l.concurrency === full ? ' ' : ''}`,
      full: l.concurrency === full,
      rate: l.replies_per_gpu_s == null ? 'failed' : sig(l.replies_per_gpu_s),
      w: (l.replies_per_gpu_s ?? 0) / max,
    })),
  };
}

/* ---------------- each figure's record ---------------- */
/* a record's key in the page's names */
const nameOf = (k: string): string =>
  k
    .replace(/_/g, ' ')
    .replace(/\bgpu\b/g, 'GPU')
    .replace(/\bcpu(s?)\b/g, 'CPU$1')
    .replace(/\bmultiple$/, 'vs serving');
export type RecordRow = {
  /* the row's figures, then its device use (§4.2 #12) */
  key: string;
  name: string;
  n: string | null;
  nil: string;
  unit: string;
  range: string;
  count: string;
  scope: string;
  grade: string;
  source: string | null;
};
export function records(c: Ctx): RecordRow[] | null {
  const { row, gpu } = c;
  if (!row?.figures) return null;
  const { cpu_model: _, ...device } = row.device ?? {};
  const list = [
    ...Object.entries(row.figures).map(([k, f]) => ({ at: 'row', k, f })),
    ...Object.entries(device).flatMap(([k, f]) => (f ? [{ at: 'device', k, f }] : [])),
  ];
  return list.map(({ at, k, f }) => {
    /* the CPUs busy during prove are a count of CPUs, not of replies */
    const g = k === 'cpus_busy_mean' ? { ...f, unit: 'CPUs' } : f;
    const v = vfig(g);
    return {
      key: `${at}:${k}`,
      name: nameOf(k),
      n: v ? v.num : null,
      nil: (f.null_reason || 'none').replace(/_/g, ' '),
      unit: g.unit === 'token/gpu_s' ? `tokens/s per ${gpu}` : vunit(g.unit)[0],
      range: v?.range ?? '',
      count: f.n == null ? '' : String(f.n),
      scope: f.scope || '',
      grade: f.grade || '',
      source: f.source || null,
    };
  });
}

/* ---------------- figures taken by an earlier method ---------------- */
/* §11.4: the figures a note of a record made before STANDARD.md touches, in the page's names */
const FIGURE_NAME: Readonly<Record<number, string>> = {
  1: 'further reply',
  2: 'generation',
  3: 'proving',
  4: 'cost vs serving',
  5: 'proving vs serving',
  7: 'one-time work',
  8: 'one-time mark',
  10: 'proved rate',
  12: 'device use',
  13: 'verify time',
  14: 'proof size',
  16: 'top-token agreement',
  17: 'checks',
};
export type Captured = { key: string; figures: string; words: string };
/* each note of the row touching one of `figures`, with the figures it touches and the runs that show it */
export function captured(c: Ctx, figures: readonly number[]): Captured[] {
  return (c.row?.capture ?? [])
    .filter((x) => x.figures.some((f) => figures.includes(f)))
    .map((x) => ({
      key: x.note,
      figures: x.figures.map((f) => FIGURE_NAME[f] ?? `figure ${f}`).join(', '),
      words: `${x.note} (${plural(x.runs.length, 'run')})`,
    }));
}
