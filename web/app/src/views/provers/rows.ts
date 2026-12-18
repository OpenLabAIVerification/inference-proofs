/* Side by side: the rows of the ledger, one row a quantity, one unit a quantity, and what each cell shows. */
import type { Board, BoardSystem } from '../../app/board';
import { standing, type World } from '../../card';
import { val } from '../../card/model';
import type { Criterion, Rung } from '../../data/ip';
import { fmt } from '../../lib/format';

/* a value of a cell: a figure with its unit (and its number, for a bar), a word where a figure is missing, or one of the
   pieces the row draws (a model's chip, a standing, a grade and its cell) */
export type Value =
  | { kind: 'fig'; t: string; n: number }
  | { kind: 'nil'; word: string }
  | { kind: 'chip'; rung: Rung }
  | { kind: 'standing'; s: BoardSystem }
  | { kind: 'grade'; c: Criterion };
/* what a row holds under its values: nothing, or what keeps each prover from passing */
export type Under = { kind: 'none' } | { kind: 'miss'; list: { id: string; name: string; text: string }[] };
export type Row =
  /* the one model of the two provers (or of the one laid), across the row */
  | { kind: 'whole'; k: string; part: string; both: boolean; rung: Rung }
  | {
      kind: 'values';
      k: string;
      part: string;
      name: string;
      /* the two models: a band on each side of the name */
      ends: boolean;
      /* the first row of a group: a rule over it */
      sep: boolean;
      /* each value, and its length against the larger of the two when the provers share one model (else null) */
      a: { v: Value; bar: number | null } | null;
      b: { v: Value; bar: number | null } | null;
      under: Under;
    };

/* what keeps a prover from passing: the checks failed, the checks still open (the card's words) */
export function missing(s: BoardSystem, st: { detail: string; open: string }): string {
  if (s.passed) return st.detail;
  const failed = s.checks.filter((c) => c.state === 'failed');
  const und = s.checks.filter((c) => c.state !== 'held' && c.state !== 'failed');
  const bits: string[] = [];
  if (failed.length) bits.push(`${failed.length} failed (${failed.map((c) => c.name).join(', ')})`);
  if (und.length) bits.push(`${und.length} ${st.open} (${und.map((c) => c.name).join(', ')})`);
  return bits.join('; ');
}

type Get = (s: BoardSystem) => Value;
const num =
  (get: (s: BoardSystem) => Parameters<typeof val>[0], f: (v: number) => string): Get =>
  (s) => {
    const v = val(get(s));
    return v == null ? { kind: 'nil', word: 'not measured' } : { kind: 'fig', t: f(v), n: v };
  };
type Spec = { k: string; part: string; name: string; get: Get; ends?: true; sep?: true; bar?: true; under?: Under };

/* the rows: one row a quantity, one unit a quantity */
export function ledgerRows(w: World, ip: Board['ip'], a: BoardSystem | null, b: BoardSystem | null): Row[] {
  const one = !!a && !!b && a.rungRef === b.rungRef;
  const any = a ?? b;
  const specs: Spec[] = [];
  const rows: Row[] = [];
  if (a && b && !one) {
    specs.push(
      {
        k: 'model',
        part: 'model',
        name: 'Model',
        ends: true,
        get: (s) => ({ kind: 'chip', rung: s.rungRef }),
      },
      {
        k: 'serving',
        part: '',
        name: 'Serving baseline',
        get: num((s) => s.rungRef.serving.seconds, fmt.gpus),
      },
    );
  } else if (any) rows.push({ kind: 'whole', k: 'model', part: 'model', both: !!(a && b), rung: any.rungRef });
  const miss = [a, b].filter((s): s is BoardSystem => !!s && !s.passed);
  specs.push(
    {
      k: 'standing',
      part: 'standing',
      name: `${any ? any.checks.length : Object.keys(ip.check_names).length} checks`,
      get: (s) => ({ kind: 'standing', s }),
      under: miss.length
        ? { kind: 'miss', list: miss.map((s) => ({ id: s.id, name: s.name, text: missing(s, standing(w, s)) })) }
        : { kind: 'none' },
    },
    {
      k: 'proving',
      part: 'proving',
      sep: true,
      name: 'Proving cost',
      get: num((s) => s.proving_x, fmt.x),
      bar: true,
    },
    {
      k: 'total',
      part: 'total',
      name: 'Total cost',
      get: num((s) => s.total_x, fmt.x),
      bar: true,
    },
    {
      k: 'rpp',
      part: 'replies-per-proof',
      name: 'Replies per proof',
      get: (s) =>
        s.replies_per_proof == null
          ? { kind: 'nil', word: 'not stated' }
          : { kind: 'fig', t: String(s.replies_per_proof), n: s.replies_per_proof },
    },
    { k: 'once', part: 'one-time', name: 'One-time work', get: num((s) => s.once.seconds, fmt.gpus), bar: true },
    { k: 'size', part: 'proof-size', name: 'Proof size', get: num((s) => s.proof_bytes, fmt.mb), bar: true },
    { k: 'verify', part: 'verify-time', name: 'Verify time', get: num((s) => s.verify_s, fmt.s), bar: true },
    {
      k: 'fidelity',
      part: 'fidelity',
      name: 'Token match',
      get: (s) =>
        s.fidelity.percent == null
          ? { kind: 'nil', word: 'not measured' }
          : { kind: 'fig', t: fmt.pct(s.fidelity.percent), n: s.fidelity.percent },
    },
  );
  Object.entries(ip.criteria_names).forEach(([id, name], i) => {
    specs.push({
      k: `c-${id}`,
      part: `criterion:${id}`,
      name,
      ...(i ? {} : { sep: true as const }),
      get: (s) => {
        const c = s.criteria.find((x) => x.id === id);
        return c ? { kind: 'grade', c } : { kind: 'nil', word: 'not stated' };
      },
    });
  });
  for (const sp of specs) {
    const va = a ? sp.get(a) : null;
    const vb = b ? sp.get(b) : null;
    const na = va?.kind === 'fig' ? va.n : null;
    const nb = vb?.kind === 'fig' ? vb.n : null;
    /* a value as a length, in the model's ink, when the two provers share one model */
    const mx = one && sp.bar && na != null && nb != null ? Math.max(na, nb) : 0;
    const bar = (n: number | null): number | null => (mx && n != null ? n / mx : null);
    rows.push({
      kind: 'values',
      k: sp.k,
      part: sp.part,
      name: sp.name,
      ends: !!sp.ends,
      sep: !!sp.sep,
      a: va ? { v: va, bar: bar(na) } : null,
      b: vb ? { v: vb, bar: bar(nb) } : null,
      under: sp.under ?? { kind: 'none' },
    });
  }
  return rows;
}
