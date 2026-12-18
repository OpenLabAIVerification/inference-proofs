/* What the steps of Learn are made of: the parts of the drawing, the chapters, a prover on its model as a step reads
   it, the figures a step needs, what a check alters in the drawing and the step each check and criterion has, the
   names other places give a step. Pure. */
import type { BoardSystem } from '../../app/board';
import { shortModel, val } from '../../card/model';
import type { Figure, Rung } from '../../data/ip';

export type It = 'once' | 'prompt' | 'model' | 'reply' | 'proof' | 'verifier';
export const ALLP: readonly It[] = ['once', 'prompt', 'model', 'reply', 'proof', 'verifier'];
export type Span = readonly [It, It];

/* the chapters: their name, and the short name of the rail */
export const CH: readonly (readonly [string, string])[] = [
  ['The request', 'Request'],
  ['Cost', 'Cost'],
  ['The proof', 'Proof'],
  ['Six checks', 'Checks'],
  ['Trust criteria', 'Trust'],
  ['The card', 'Card'],
];

/* a prover on its model: what a step reads */
export type Ctx = { s: BoardSystem; r: Rung; sv: Rung['serving']; name: string; model: string };
export const ctx = (s: BoardSystem): Ctx => ({
  s,
  r: s.rungRef,
  sv: s.rungRef.serving,
  name: s.name,
  model: shortModel(s.rungRef.model),
});

export const has = (o: Figure | number | null | undefined): boolean => val(o) != null;

/* the figures a step needs of the whole reply */
export const whole = (c: Ctx): boolean => has(c.s.total_x) && has(c.s.total_s) && has(c.sv.seconds);
export const perProof = (n: number): string => (n === 1 ? '1 reply' : `${n} replies`);

export type Draw = {
  lit: readonly It[];
  at: Span;
  alt?: 'model' | 'prompt' | 'reply';
  strike?: boolean;
  verdict: Readonly<Record<string, string>>;
};
const REJ = { held: 'Rejected', failed: 'Accepted' };
export const CHECK_DRAW: Readonly<Record<string, Draw>> = {
  run: {
    lit: ['prompt', 'model', 'reply', 'proof', 'verifier'],
    at: ['prompt', 'verifier'],
    verdict: { held: 'Accepted' },
  },
  model: { lit: ['model', 'proof', 'verifier'], at: ['model', 'model'], alt: 'model', verdict: REJ },
  prompt: { lit: ['prompt', 'proof', 'verifier'], at: ['prompt', 'prompt'], alt: 'prompt', verdict: REJ },
  reply: { lit: ['reply', 'proof', 'verifier'], at: ['reply', 'reply'], alt: 'reply', verdict: REJ },
  no_weight_file: {
    lit: ['prompt', 'reply', 'proof', 'verifier'],
    at: ['verifier', 'verifier'],
    strike: true,
    verdict: { held: 'Verdict reached' },
  },
  fidelity: { lit: ['model', 'reply'], at: ['model', 'reply'], verdict: {} },
};
export const CRIT_DRAW: Readonly<Record<string, { lit: readonly It[]; at: Span }>> = {
  unforgeable: { lit: ['proof', 'verifier'], at: ['proof', 'proof'] },
  weights_hidden: { lit: ['model', 'proof'], at: ['model', 'proof'] },
  faithful_model: { lit: ['model', 'reply'], at: ['model', 'reply'] },
  machine_checked: { lit: ['proof', 'verifier'], at: ['verifier', 'verifier'] },
  no_trusted_party: { lit: ['once', 'verifier'], at: ['once', 'once'] },
};
export const CHECK_STEP: Readonly<Record<string, string>> = {
  run: 'run-check',
  model: 'model-check',
  prompt: 'prompt-check',
  reply: 'reply-check',
  no_weight_file: 'verify-check',
  fidelity: 'fidelity-check',
};
export const CRIT_STEP: Readonly<Record<string, string>> = {
  unforgeable: 'integrity',
  weights_hidden: 'confidentiality',
  faithful_model: 'fidelity-criterion',
  machine_checked: 'formally-verified',
  no_trusted_party: 'trust-assumptions',
};

export type Step = {
  id: string;
  ch: number;
  title: string;
  /* the name in the row of tabs and the hub's list, when it is not the title */
  tab?: string;
  check?: string;
  crit?: string;
  /* the part of the card the step prints, and the parts printed with it */
  part?: string;
  also?: readonly string[];
  /* the part pointed at, when the step prints none */
  mark?: string;
  /* the side of the card the step prints on */
  side?: 'front' | 'back';
  lit: readonly It[];
  brk: readonly Span[];
  born?: readonly It[];
  play?: 'both' | 'write';
  scan?: boolean;
  fid?: boolean;
  subs?: boolean;
  labels?: false;
  final?: boolean;
  /* the step has no figure for this prover */
  nil?: (c: Ctx) => boolean;
  /* the tag on the proof: the replies one proof covers */
  ptag?: (c: Ctx) => string;
};

export const ALIAS0: Readonly<Record<string, string>> = {
  proof: 'statement',
  once: 'one-time-work',
  'one-time': 'one-time-work',
  total: 'writing',
  cost: 'writing',
  size: 'proof-size',
  verify: 'checking',
  'verify-time': 'checking',
  'check-time': 'checking',
  checks: 'run-check',
  check: 'run-check',
  passed: 'standing',
  trust: 'criteria',
  glyph: 'criteria',
  model: 'models',
  position: 'models',
  sessions: 'proving',
  'fidelity-figure': 'fidelity',
  multiple: 'writing',
  'replies-per-proof': 'proving',
  name: 'request',
  imprint: 'card',
  pin: 'card',
  order: 'models',
  'the-card': 'card',
};
