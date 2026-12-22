/* Runs: the sessions the figures are means over, one line each with its replies accepted and its files; the ones not
   counted; and our checks on one line. */
import { NoRecord, Rec, T } from './bits';
import { CheckLine } from './Checks';
import type { Ctx } from './ctx';
import { count } from './figures';
import { type SessionRow, sessionsView } from './runs';
import { Sec } from './Sec';
import { SecHead } from './SecHead';

function Session({ x, accepted }: { x: SessionRow; accepted: string | null }) {
  return (
    <li>
      <b className="d">{T(x.slot == null ? 'Session' : `Session ${x.slot}`)}</b>
      <span>{T(x.run)}</span>
      <span>{accepted ? T(accepted) : null}</span>
      {x.files ? (
        <span className="prover-runs-f">
          <Rec path={x.files.record} label={`record of run ${x.run}`}>
            record
          </Rec>
          <Rec path={x.files.manifest} label={`manifest of run ${x.run}`}>
            manifest
          </Rec>
          <Rec path={x.files.log} label={`log of run ${x.run}`}>
            log
          </Rec>
        </span>
      ) : null}
    </li>
  );
}

export function Runs({ c }: { c: Ctx }) {
  const v = sessionsView(c);
  const accepted = (slot: number | null): string | null => {
    const r = c.row?.replies?.sessions?.find((x) => x.slot === slot);
    return r ? `${count(r.accepted)} of ${count(r.asked)} replies accepted` : null;
  };
  return (
    <Sec k="runs" part="checks">
      <SecHead id={c.s.id} k="runs" name="What did we run?" />
      {v.kind === 'none' ? (
        <NoRecord what="session" />
      ) : (
        <>
          <ol className="prover-runs">
            {v.rows.map((x) => (
              <Session key={x.key} x={x} accepted={accepted(x.slot)} />
            ))}
          </ol>
          {v.kept ? <p className="prover-sub prover-foot-note">{T(v.kept.words)}</p> : null}
        </>
      )}
      <CheckLine c={c} />
    </Sec>
  );
}
