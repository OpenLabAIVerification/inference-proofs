/* The 24 steps of Learn in 6 chapters, without their bodies: one request followed until the card is whole. What each
   step lights in the drawing, the part of the card it prints and the side it prints on, and which steps a prover has
   no figure for (nil: its tab stays, Next and Previous pass over it). The cost chapter opens on the headline, the
   proving multiple on the front (STANDARD.md §4.2 #5, the one the order ranks by), then the whole reply, generation
   included, on the back (#4). Pure. */
import type { IP } from '../../data/ip';
import { ALLP, CHECK_DRAW, CHECK_STEP, CRIT_DRAW, CRIT_STEP, has, perProof, type Step, whole } from './kinds';

export function stepList(ip: IP): Step[] {
  const CK = Object.keys(ip.check_names);
  const CR = Object.keys(ip.criteria_names);
  const ALLP_ = ALLP;
  return [
    {
      id: 'request',
      ch: 0,
      title: 'One request',
      lit: ['prompt', 'model', 'reply'],
      brk: [['prompt', 'reply']],
      subs: true,
      play: 'both',
    },
    {
      id: 'serving',
      ch: 0,
      title: 'Baseline serving',
      lit: ['prompt', 'model', 'reply'],
      brk: [['prompt', 'reply']],
      mark: 'model',
      nil: (c) => !has(c.sv.seconds),
    },
    {
      id: 'statement',
      ch: 0,
      title: 'What a proof shows',
      lit: ['prompt', 'model', 'reply', 'proof', 'verifier'],
      brk: [['prompt', 'proof']],
      born: ['proof', 'verifier'],
    },
    {
      id: 'proving',
      ch: 1,
      title: 'Proving one reply',
      part: 'proving',
      also: ['replies-per-proof'],
      side: 'front',
      lit: ['prompt', 'model', 'reply', 'proof'],
      brk: [
        ['prompt', 'reply'],
        ['proof', 'proof'],
      ],
      nil: (c) => !has(c.s.proving_x),
      ptag: (c) => (c.s.replies_per_proof ? perProof(c.s.replies_per_proof) : ''),
    },
    {
      id: 'writing',
      ch: 1,
      title: 'Generating and proving',
      part: 'total',
      side: 'back',
      lit: ['prompt', 'model', 'reply', 'proof'],
      brk: [
        ['model', 'reply'],
        ['proof', 'proof'],
      ],
      play: 'write',
      nil: (c) => !whole(c),
    },
    {
      id: 'one-time-work',
      ch: 1,
      title: 'One-time work',
      part: 'one-time',
      side: 'back',
      lit: ['once', 'model'],
      brk: [['once', 'once']],
      born: ['once'],
      nil: (c) => !has(c.s.once.seconds),
    },
    {
      id: 'proof-size',
      ch: 2,
      title: 'Proof size',
      part: 'proof-size',
      side: 'front',
      lit: ['proof'],
      brk: [['proof', 'proof']],
      nil: (c) => !has(c.s.proof_bytes),
    },
    {
      id: 'checking',
      ch: 2,
      title: 'Verify time',
      part: 'verify-time',
      side: 'front',
      lit: ['prompt', 'reply', 'proof', 'verifier'],
      brk: [['verifier', 'verifier']],
      scan: true,
      nil: (c) => !has(c.s.verify_s),
    },
    {
      id: 'fidelity',
      ch: 2,
      title: 'Model fidelity',
      part: 'fidelity',
      side: 'front',
      lit: ['model', 'reply'],
      brk: [['model', 'reply']],
      fid: true,
      nil: (c) => c.s.fidelity.percent == null,
    },
    ...CK.map((k): Step => {
      const d = CHECK_DRAW[k] ?? { lit: [], at: ['model', 'model'] as const, verdict: {} };
      const name = ip.check_names[k] ?? k;
      return {
        id: CHECK_STEP[k] ?? `${k}-check`,
        ch: 3,
        title: `${name} check`,
        /* the sixth check is named apart from the criterion Fidelity, wherever its step is listed */
        tab: k === 'fidelity' ? `${name} check` : name,
        check: k,
        part: `check:${k}`,
        side: 'back',
        lit: d.lit,
        brk: [d.at],
        scan: k !== 'fidelity',
      };
    }),
    {
      id: 'standing',
      ch: 3,
      title: 'Overall standing',
      part: 'standing',
      also: ['position'],
      side: 'front',
      lit: ALLP_,
      brk: [],
      labels: false,
    },
    { id: 'criteria', ch: 4, title: 'Five criteria', lit: ALLP_, brk: [], labels: false },
    ...CR.map((k): Step => {
      const d = CRIT_DRAW[k] ?? { lit: [], at: ['model', 'model'] as const };
      return {
        id: CRIT_STEP[k] ?? k,
        ch: 4,
        title: ip.criteria_names[k] ?? k,
        crit: k,
        part: `criterion:${k}`,
        side: 'front',
        lit: d.lit,
        brk: [d.at],
      };
    }),
    {
      id: 'models',
      ch: 5,
      title: 'Comparing within a model',
      mark: 'model',
      lit: ['model'],
      brk: [['model', 'model']],
      nil: (c) => !has(c.sv.seconds),
    },
    { id: 'card', ch: 5, title: 'Reading the card', final: true, lit: [], brk: [] },
  ];
}
