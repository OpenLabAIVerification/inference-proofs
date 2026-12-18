/* Statement (claim.ts): what the verifier is given, each row with the publisher's words it rests on; one fold down,
   the claim card in full. */
import { Fragment, type ReactNode } from 'react';
import { href } from '../../app/addr';
import { A } from '../../frame/link';
import { NoRecord, Out, ReadFrom, Rec, T } from './bits';
import { type Quote, statementView } from './claim';
import type { Ctx } from './ctx';
import { Fold } from './Fold';
import { Sec } from './Sec';
import { SecHead } from './SecHead';

/* the publisher's words behind a row: 'source', or 'sources 1 2 …' */
function Src({ list, of }: { list: readonly Quote[]; of: string }) {
  const [one] = list;
  if (!one) return null;
  if (list.length === 1)
    return (
      <Out href={one.url} label={`source: ${of}`}>
        source
      </Out>
    );
  return (
    <>
      {'sources '}
      {list.map((q) => (
        <Fragment key={q.n}>
          {q.n > 1 ? ' ' : null}
          <Out href={q.url} label={`source ${q.n}: ${of}`}>
            {String(q.n)}
          </Out>
        </Fragment>
      ))}
    </>
  );
}
const NotStated = () => <span className="muted">not stated</span>;

function Row({ name, value, quotes }: { name: string; value: ReactNode; quotes: ReactNode }) {
  return (
    <tr>
      <th className="label" scope="row">
        {name}
      </th>
      <td className="prover-st-v">{value}</td>
      <td className="prover-st-s">{quotes}</td>
    </tr>
  );
}

export function Statement({ c }: { c: Ctx }) {
  const { s } = c;
  const v = statementView(c);
  if (v.kind === 'none')
    return (
      <Sec k="statement">
        <SecHead id={s.id} k="statement" name="Statement" />
        {v.words ? <p className="prover-prose">{T(v.words)}</p> : null}
        <NoRecord what="statement" />
      </Sec>
    );
  return (
    <Sec k="statement">
      <SecHead id={s.id} k="statement" name="Statement" />
      <table className="prover-table prover-st" aria-label="Verified statement details">
        <tbody>
          <Row
            name="Verifier"
            value={<code>{v.program}</code>}
            quotes={v.card ? <Rec path={v.card}>claim card</Rec> : null}
          />
          <Row
            name="From commitment record"
            value={T(v.commit.words)}
            quotes={<Src list={v.commit.quotes} of="From commitment record" />}
          />
          <Row
            name="From request"
            value={T(v.request.words)}
            quotes={<Src list={v.request.quotes} of="From request" />}
          />
          <Row
            name="From proof"
            value={
              <>
                {T(v.proof.words)}
                {v.proof.caveat ? (
                  <span className="prover-sub prover-cav">
                    {T(v.proof.caveat)}
                    <A className="lnk" href={href(['learn', 'read', 'statement'])}>
                      Unverified boundaries
                    </A>
                  </span>
                ) : null}
              </>
            }
            quotes={<Src list={v.proof.quotes} of="From proof" />}
          />
          <Row name="Decoding" value={T(v.decoding.words)} quotes={<Src list={v.decoding.quotes} of="Decoding" />} />
          <Row
            name="Not verified"
            value={v.unchecked.listed ? 'See full claim card below' : <NotStated />}
            quotes={<Src list={v.unchecked.quotes} of="Not verified" />}
          />
          <Row
            name="Architecture"
            value={v.architecture.words ? T(v.architecture.words) : <NotStated />}
            quotes={<Src list={v.architecture.quotes} of="Architecture" />}
          />
        </tbody>
      </table>
      <Fold at="statement/claim-card" summary={T(v.full.summary)}>
        <dl className="prover-said">
          {v.full.rows.map((r) => (
            <div key={r.id}>
              <dt className="label">{r.name}</dt>
              <dd>
                {r.quotes.length ? (
                  r.quotes.map((q) => (
                    <p key={q.n}>
                      {T(`${q.text} `)}
                      <Out href={q.url} label={`source of quote ${q.n}`}>
                        source
                      </Out>
                    </p>
                  ))
                ) : (
                  <NotStated />
                )}
              </dd>
            </div>
          ))}
        </dl>
        <ReadFrom path={v.card} />
      </Fold>
    </Sec>
  );
}
