/* Where a prover stands on each criterion, from the facts its grade is computed from (STANDARD.md §8.2 to §8.6): one
   drawing that shows what it has and what it misses. Nothing is graded here: the grade is the board's. A fact
   the publisher does not state is said so, never guessed. */
import { pct as pctFig } from '../../lib/format';
import type { Ctx, VGlyph } from './ctx';
import { count } from './figures';

type Facts = NonNullable<VGlyph['facts']>;
/* one thing the criterion asks for: a cell of the drawing, filled when the prover has it, with its state in words */
export type Cell = { key: string; label: string; has: boolean; word: string };
/* a row of cells, each held or missing; under it, for Confidentiality, the things a proof leaves visible */
export type Cells = {
  kind: 'cells';
  caption: string;
  cells: Cell[];
  /* one a visible thing: true when it is shaped by the weights */
  visible: { list: { key: number; fitted: boolean }[]; words: string } | null;
};
/* the share of same tokens on a line from 0 to 100 %, cut where the grades change, among the model's own copies: every
   length on it is a share of the whole. ink: the grade's cell; range: the zone in words */
export type Zone = { key: string; label: string; ink: string; from: number; to: number; range: string; here: boolean };
export type Match = {
  kind: 'match';
  me: { at: number; v: string } | null;
  zones: Zone[];
  copies: { key: string; label: string; v: string; at: number }[];
};
/* who has to be trusted besides the mathematics, from nobody to one party */
export type Trusted = { kind: 'trusted'; steps: { key: string; label: string; here: boolean }[] };
export type Drawing = Cells | Match | Trusted;
/* note: the one fact the drawing cannot show, or null */
export type Stand = { drawing: Drawing; note: string | null };

const cell = (key: string, label: string, has: boolean, no: string, yes = 'Yes'): Cell => ({
  key,
  label,
  has,
  word: has ? yes : no,
});

/* ---------------- Integrity (§8.2) ---------------- */
const MET_EXPONENT = 128;
function integrity(f: Facts): Stand {
  const terms = f.terms ?? [];
  const least = terms.length ? Math.min(...terms) : null;
  const silent = least == null;
  /* a condition the publisher is silent on reads so; one its words rule out reads missing */
  const no = (said: boolean): string => (silent || !said ? 'Not stated' : 'No');
  const each = !silent && !!f.one_reply && (f.batch_size === 1 || f.batch === 'each_member');
  return {
    note: silent ? 'The publisher states no limit on how often a fake reply could pass.' : null,
    drawing: {
      kind: 'cells',
      caption: 'The guarantee against fake replies is',
      visible: null,
      cells: [
        cell(
          'basis',
          'proved as a theorem',
          !silent && f.basis === 'proved',
          f.basis === 'conjectured' ? 'Conjectured' : 'Not stated',
        ),
        cell(
          'adversary',
          'against any dishonest prover',
          !silent && f.adversary === 'any_prover',
          no(f.adversary === 'weaker'),
        ),
        cell(
          'program',
          'for the verifier we ran',
          !silent && (f.program === 'proved' || f.program === 'stated'),
          'Not stated',
        ),
        cell('each', 'for each individual reply', each, no(f.batch === 'together' || f.one_reply === false)),
        cell('conditions', 'shown to hold on our files', !silent && f.conditions_shown === true, 'Not shown'),
        cell('exponent', 'strong enough for Met', !silent && least >= MET_EXPONENT, silent ? 'Not stated' : 'No'),
      ],
    },
  };
}

/* ---------------- Confidentiality (§8.3) ---------------- */
function confidentiality(f: Facts, g: VGlyph): Stand {
  const fitted = f.fitted?.length ?? 0;
  const said = f.stated === true;
  const given = f.verifier_gets_weights;
  const run = f.proof === 'configuration_run';
  const things = `${f.at_least ? 'At least ' : ''}${count(f.visible_count ?? 0)}`;
  const shaped = fitted
    ? `${count(fitted)} ${fitted === 1 ? 'depends' : 'depend'} on the weights`
    : 'none depends on the weights';
  return {
    note: f.stated === false ? 'The publisher says a proof does not hide the weights.' : null,
    drawing: {
      kind: 'cells',
      caption: 'The model’s weights are',
      cells: [
        cell('given', 'kept from the verifier', given === false, given === true ? 'No' : 'Not stated'),
        cell('stated', 'said to stay hidden', said, f.stated === false ? 'No' : 'Not stated'),
        cell('method', 'proved to stay hidden by the method', run || f.proof === 'protocol', 'No proof'),
        cell('run', 'proved to stay hidden in our setup', run, 'No proof'),
        cell(
          'programs',
          'said to stay hidden in the programs we ran',
          f.programs === 'stated',
          f.programs === 'expected' ? 'Only expected' : 'Not stated',
        ),
        cell(
          'fitted',
          'not hinted at by anything visible',
          !!f.listed && fitted === 0,
          f.listed ? 'Some hints' : 'Not listed',
        ),
      ],
      visible: f.listed
        ? {
            list: (g.visible ?? []).map((x, key) => ({ key, fitted: x.tag === 'fitted_to_weights' })),
            words: `${things} items stay visible; ${shaped}`,
          }
        : null,
    },
  };
}

/* ---------------- Fidelity (§8.4) ---------------- */
const COPIES: ReadonlyArray<readonly [string, string]> = [
  ['q4_k_m', '4-bit copy'],
  ['q8_0', '8-bit copy'],
];
const share = (v: number): string => pctFig(v).replace(/\s*%$/, '');
function fidelity(c: Ctx, f: Facts): Stand | null {
  const upper = f.upper?.value;
  const green = f.green?.value;
  const bar = c.s.fidelity.bar;
  if (upper == null || green == null || bar == null) return null;
  const copies = COPIES.flatMap(([id, label]) => {
    const v = c.vr?.top_token?.controls?.find((x) => x.id === id)?.percent;
    return v == null ? [] : [{ key: id, label, v }];
  });
  /* the pooled figure (§7.4), as every other place prints it, for the prover as for the copies */
  const own = c.s.fidelity.percent ?? null;
  const at = (v: number): number => v / 100;
  const step = c.s.criteria.find((x) => x.id === 'faithful_model');
  const here = step?.ink === 'amber' ? step.step : step?.ink;
  const zone = (key: string, label: string, ink: string, from: number, to: number): Zone => ({
    key,
    label,
    ink,
    from: at(from),
    to: at(to),
    range: `${from === 0 ? '0' : share(from)} to ${to === 100 ? '100' : share(to)} %`,
    here: here === key,
  });
  const drawing: Match = {
    kind: 'match',
    me: own == null ? null : { at: at(own), v: share(own) },
    zones: [
      zone('red', 'Failed', 'is-red', 0, bar),
      zone('amber_lower', 'Partly met', 'is-amber is-lower', bar, upper),
      zone('amber_upper', 'Mostly met', 'is-amber', upper, green),
      zone('green', 'Met', 'is-green', green, 100),
    ],
    copies: copies.map((x) => ({ key: x.key, label: x.label, v: share(x.v), at: at(x.v) })),
  };
  return { drawing, note: 'The 4-bit and 8-bit copies are the same model, compressed.' };
}

/* ---------------- Formally verified (§8.5) ---------------- */
type Formal = NonNullable<VGlyph['formal']>;
const REACH_RANK: Readonly<Record<string, number>> = { protocol: 1, protocol_and_statement: 2, verifier_run: 3 };
function formally(fm: Formal): Stand {
  const stated = fm.reach !== 'not_stated' && fm.reach !== 'none';
  const n = REACH_RANK[fm.reach] ?? 0;
  const link = (key: string, label: string, has: boolean): Cell =>
    cell(key, label, has, stated ? 'Not proved' : 'Not stated', 'Proved');
  const built = fm.build?.status === 'built';
  return {
    note:
      stated && built ? `We rebuilt the proof ourselves in ${fm.tool ?? 'its proof assistant'}, and it passed.` : null,
    drawing: {
      kind: 'cells',
      caption: 'A proof assistant has checked',
      visible: null,
      cells: [
        link('method', 'the proof method', n >= 1),
        link('model', 'the model’s computation', n >= 2 && fm.conclusion === 'model'),
        link('verifier', 'the verifier we ran', n >= 3),
        link('inputs', 'the code that reads its files', n >= 3 && fm.input_code_unverified === false),
      ],
    },
  };
}

/* ---------------- Trust assumptions (§8.6) ---------------- */
const TRUSTED: ReadonlyArray<readonly [string, string, readonly string[]]> = [
  ['nobody', 'Nobody', ['transparent']],
  ['ceremony', 'One person in a public ceremony', ['open_ceremony']],
  ['fixed', 'One member of a fixed group', ['fixed_parties']],
  ['one', 'One company or one chip', ['single_party_setup', 'hardware_key', 'trusted_key']],
];
function trust(f: Facts): Stand {
  const on = f.rests_on ?? 'not_stated';
  const drawing: Trusted = {
    kind: 'trusted',
    steps: TRUSTED.map(([key, label, of]) => ({ key, label, here: of.includes(on) })),
  };
  return { drawing, note: trustNote(f, drawing) };
}
function trustNote(f: Facts, d: Trusted): string | null {
  if (!d.steps.some((x) => x.here)) return 'The publisher does not say who has to be trusted.';
  if (f.publicly_checkable === false) return 'Not everyone can check a proof.';
  if (f.clause === 'reading') return 'Our reading: no single sentence from the publisher says this.';
  return f.rests_on === 'open_ceremony' ? 'The setup made a secret, lost if one participant was honest.' : null;
}

export function standOf(c: Ctx, g: VGlyph | null): Stand | null {
  if (!g) return null;
  if (g.id === 'machine_checked') return g.formal ? formally(g.formal) : null;
  const f = g.facts;
  if (!f) return null;
  switch (g.id) {
    case 'unforgeable':
      return integrity(f);
    case 'weights_hidden':
      return confidentiality(f, g);
    case 'faithful_model':
      return fidelity(c, f);
    case 'no_trusted_party':
      return trust(f);
    default:
      return null;
  }
}

/* ---------------- the first line of the page ----------------
   What the multiple means, in a time anyone knows: one second of serving, and the time proving it takes on the same
   GPU. The multiple itself, its unit changed and nothing else (STANDARD.md §4.2 #5). */
export function secondsWords(x: number): string {
  const one = (v: number, unit: string): string =>
    `${v.toLocaleString('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 })} ${unit}`;
  if (x < 60) return one(x, 'seconds');
  if (x < 3600) return one(x / 60, 'minutes');
  return one(x / 3600, 'hours');
}
