/* Statement: what the verifier is given, from the claim card, each row with the publisher's words it rests on; one fold
   down, the claim card in full. */
import type { Ctx } from './ctx';
import { count, plural } from './figures';

/* the publisher's words behind a row, numbered as the row prints them (one is 'source', more are 1, 2, …) */
export type Quote = { n: number; text: string; url: string };
const numbered = (list: readonly { text: string; url: string }[]): Quote[] => list.map((q, i) => ({ n: i + 1, ...q }));

export type StatementView =
  | { kind: 'none'; words: string | null }
  | {
      kind: 'card';
      program: string | undefined;
      card: string | null;
      commit: { words: string; quotes: Quote[] };
      request: { words: string; quotes: Quote[] };
      proof: { words: string; caveat: string | null; quotes: Quote[] };
      decoding: { words: string; quotes: Quote[] };
      unchecked: { listed: boolean; quotes: Quote[] };
      architecture: { words: string | null; quotes: Quote[] };
      /* the claim card in full: each row's quotes, numbered through the card */
      full: { summary: string; rows: { id: string; name: string; quotes: Quote[] }[] };
    };

const NAMES: Readonly<Record<string, string>> = {
  commit_record: 'From commitment record',
  request: 'From request',
  proof: 'From proof',
  decoding: 'Decoding',
  unchecked: 'Not verified',
  architecture: 'Architecture',
};

export function statementView(c: Ctx): StatementView {
  const { s, ip, row } = c;
  const st = row?.statement;
  if (!row || !st) return { kind: 'none', words: s.security?.words ?? null };
  const said = (id: string): Quote[] => numbered((st.rows ?? []).find((r) => r.id === id)?.said ?? []);
  const files = (n: number): string => plural(n, 'file');
  const dec = ip.request.decoding;
  let qn = 0;
  const full = (st.rows ?? []).map((r) => ({
    id: r.id,
    name: NAMES[r.id] ?? r.id,
    quotes: (r.said ?? []).map((q) => ({ n: ++qn, ...q })),
  }));
  let caveat: string | null = null;
  if (st.proof_caveat) {
    caveat = st.proof_caveat.includes('--unsound-skip')
      ? 'Caveat: the adapter does not yet reject proofs generated with --unsound-skip-* flags (not tested). '
      : `${st.proof_caveat.replace(/^b/, 'B')}. `;
  }
  return {
    kind: 'card',
    program: st.program ?? undefined,
    card: st.card ?? null,
    commit: { words: `the commitment, ${files((st.verifier_files ?? []).length)}`, quotes: said('commit_record') },
    request: {
      words: `the prompt (${count(st.prompt_tokens ?? 0)} token ids)${st.reply === 'record' ? `, our ${count(st.output_tokens ?? 0)}-token reply` : ''}`,
      quotes: said('request'),
    },
    proof: {
      words: `${files(st.proof_files ?? 0)}${st.reply === 'proof' ? ', and the verifier reads the reply from them' : ''}`,
      caveat,
      quotes: said('proof'),
    },
    decoding: { words: `${dec}, at every reply position`, quotes: said('decoding') },
    unchecked: { listed: said('unchecked').length > 0, quotes: said('unchecked') },
    architecture: {
      words: st.architecture_visible ? `visible: ${st.architecture_visible}` : null,
      quotes: said('architecture'),
    },
    full: { summary: `Full claim card (${plural(qn, 'quote')})`, rows: full },
  };
}
