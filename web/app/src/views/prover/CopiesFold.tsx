/* Fidelity, one fold down (copies.ts): the proved copy, the copies and this prover in one table, the original weights,
   the engines and the prompts. */
import { Fragment } from 'react';
import { term as termAddr } from '../../app/addr';
import { A } from '../../frame/link';
import { Kv, Out, ReadAsLine, ReadFrom, Rec, T, Term } from './bits';
import { type Agree, type CopyRow, copiesView, type Kl, type MeRow, type Proved } from './copies';
import type { Ctx } from './ctx';
import type { PWords } from './scale';

/* a p-value joined to the words before and after it */
function P({ before, p, after = '' }: { before: string; p: PWords | null; after?: string }) {
  if (!p) return T(before + after);
  return (
    <>
      {T(before + p.head)}
      {p.sup ? <sup>{p.sup}</sup> : null}
      {p.tail || after ? T(p.tail + after) : null}
    </>
  );
}
/* a copy's code, after its name */
function Code({ code }: { code: string | null }) {
  if (!code) return null;
  return (
    <>
      {' '}
      <span className="muted">{`(${code})`}</span>
    </>
  );
}
const KlCell = ({ k }: { k: Kl }) =>
  k == null ? <span className="muted">not measured</span> : <b className="data">{k}</b>;
const klUnit = (k: Kl): string | undefined => (k == null ? undefined : 'nats/token');
function AgreeCell({ a }: { a: Agree }) {
  if (!a) return <span className="muted">none</span>;
  return (
    <span className="prover-nw">
      <b className="data">{a.pct}</b> <span className="muted">%</span>
    </span>
  );
}

function ProvedCopy({ p }: { p: Proved }) {
  return (
    <>
      <Rec path={p.record}>{p.proved}</Rec>
      {p.source ? (
        <>
          {T(p.words)}
          <Out href={p.source}>{p.basis}</Out>
        </>
      ) : null}
      {'.'}
      <ReadAsLine r={p.readAs} />
      {p.format ? (
        <>
          {T(p.format.words)}
          {p.format.quotes.map((q, i) => (
            <Fragment key={q.url}>
              {i ? ' ' : null}
              <Out href={q.url} cls="ext prover-qt">{`“${q.text}”`}</Out>
            </Fragment>
          ))}
        </>
      ) : null}
    </>
  );
}

/* the cells every row has: agreement, matched leading tokens, KL, and KL on fixed texts when the table has it */
function Cells({ x, six }: { x: CopyRow | MeRow; six: boolean }) {
  return (
    <>
      <td data-l="Top-token agreement">
        <AgreeCell a={x.agree} />
      </td>
      <td className="n" data-l="Matched leading tokens" data-u={x.prefix != null ? 'tokens' : undefined}>
        {x.prefix != null ? <b className="data">{x.prefix}</b> : null}
      </td>
      <td className="n" data-l="KL divergence" data-u={klUnit(x.kl)}>
        <KlCell k={x.kl} />
      </td>
      {six ? (
        <td className="n" data-l="KL on fixed texts" data-u={klUnit(x.fixed)}>
          <KlCell k={x.fixed} />
        </td>
      ) : null}
    </>
  );
}
function CopyTr({ x, six }: { x: CopyRow; six: boolean }) {
  return (
    <tr className={x.bar ? 'is-bar' : undefined}>
      <th scope="row">
        <A className="term prover-nw" href={termAddr(x.term)}>
          {T(x.name)}
        </A>
        <Code code={x.code} />
      </th>
      <td data-l="Kind">
        <Term word="honest and damaged copies">{x.what}</Term>
        {x.bar ? ', the bar' : null}
      </td>
      <Cells x={x} six={six} />
    </tr>
  );
}
function MeTr({ x, six }: { x: MeRow; six: boolean }) {
  return (
    <>
      <tr className="is-me">
        <th scope="row">{T(x.name)}</th>
        <td data-l="Kind">this prover</td>
        <Cells x={x} six={six} />
      </tr>
      <tr className="is-me is-note">
        <td colSpan={six ? 6 : 5}>
          {x.notes.map((n) => (
            <p key={n.key}>
              <span className="label">{n.label}</span>
              {n.p ? <P before={n.p.before} p={n.p.p} /> : T(n.words ?? '')}
            </p>
          ))}
          <p>{T(x.words)}</p>
          {x.run ? <Rec path={x.run.path}>{x.run.name}</Rec> : null}
        </td>
      </tr>
    </>
  );
}

export function CopiesFold({ c }: { c: Ctx }) {
  const v = copiesView(c);
  if (!v) return null;
  return (
    <>
      <dl className="prover-said is-flat">
        <Kv k="Proved copy">{v.proved ? <ProvedCopy p={v.proved} /> : null}</Kv>
      </dl>
      {v.rows.length ? (
        <div className="prover-scroll scroll">
          <table
            className={v.six ? 'prover-table prover-cps prover-stack is-six' : 'prover-table prover-cps prover-stack'}
            aria-label="Fidelity comparison across reference copies"
          >
            <colgroup>
              <col className="prover-c-copy" />
              <col className="prover-c-kind" />
              <col className="prover-c-tta" />
              <col className="prover-c-mlt" />
              <col className="prover-c-kl" />
              {v.six ? <col className="prover-c-kl" /> : null}
            </colgroup>
            <thead>
              <tr>
                <th className="label">Replies</th>
                <th className="label">Kind</th>
                <th className="label">Top-token agreement</th>
                <th className="label n">
                  Matched leading tokens<span>tokens</span>
                </th>
                <th className="label n">
                  KL divergence<span>nats/token</span>
                </th>
                {v.six ? (
                  <th className="label n">
                    KL on fixed texts<span>nats/token</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {v.rows.map((x) =>
                x.kind === 'me' ? <MeTr key={x.key} x={x} six={v.six} /> : <CopyTr key={x.key} x={x} six={v.six} />,
              )}
            </tbody>
          </table>
        </div>
      ) : null}
      <dl className="prover-said is-flat">
        <Kv k="Original">
          {v.original ? (
            <>
              <Out href={v.original.href}>{v.original.repo}</Out>
              {T(v.original.words)}
            </>
          ) : null}
        </Kv>
        <Kv k="Engines">{v.engines ? T(v.engines) : null}</Kv>
        <Kv k="Prompts">{v.prompts ? T(v.prompts) : null}</Kv>
      </dl>
      <ReadFrom path={v.record} />
    </>
  );
}
