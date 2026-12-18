import { State } from '../../frame/pieces';
import { NoRecord, ReadFrom, Rec, T } from './bits';
import { Earlier } from './Conditions';
import { type CheckFold, type CheckRow, checksView } from './checkList';
import type { Ctx } from './ctx';
import { Fold } from './Fold';
import { captured } from './records';
import { Sec, useLit } from './Sec';
import { SecHead } from './SecHead';

function Row({ x, causes, records }: { x: CheckRow; causes: boolean; records: boolean }) {
  const lit = useLit();
  const part = `check:${x.c.id}`;
  return (
    <tr data-part={part} className={lit(part) ? 'is-lit' : undefined}>
      <th scope="row">
        <span className="h3">{T(x.name)}</span>
      </th>
      <td className="prover-ck-s">
        <State c={x.c} />
      </td>
      {causes ? (
        <td className="prover-ck-c">
          {x.cause ? <span>{T(x.cause.words)}</span> : null}
          {x.note ? <span className="prover-sub">{T(x.note)}</span> : null}
        </td>
      ) : null}
      {records ? (
        <td className="prover-ck-r" data-l="Record">
          {x.evidence ? (
            <Rec path={x.evidence.path} label={x.evidence.label}>
              {x.evidence.name}
            </Rec>
          ) : (
            <span className="muted">none</span>
          )}
        </td>
      ) : null}
    </tr>
  );
}

function Item({ x }: { x: CheckFold }) {
  return (
    <div>
      <dt className="label">{T(x.name)}</dt>
      <dd>
        {x.notes.map((t) => (
          <p key={t.n}>{T(t.text)}</p>
        ))}
        {x.ran ? (
          <p>
            <span className="label">Trials run</span>
            {T(x.ran)}
          </p>
        ) : null}
        {x.kept.map((t) => (
          <p key={t.key}>
            <span className="label">Additional trials (uncounted)</span>
            {T(t.words)}
            <Rec path={t.record} label={t.label}>
              trial record
            </Rec>
          </p>
        ))}
        {x.files.length ? (
          <p className="prover-evs">
            {x.files.map((f) => (
              <Rec key={f.key} path={f.path} label={f.label}>
                {f.text}
              </Rec>
            ))}
          </p>
        ) : null}
        {x.files.length || x.notes.length ? null : <span className="muted">none</span>}
      </dd>
    </div>
  );
}

export function Checks({ c }: { c: Ctx }) {
  const { s } = c;
  const v = checksView(c);
  return (
    <Sec k="checks" part="checks">
      <SecHead id={s.id} k="checks" name="Checks" />
      <table className="prover-table prover-ck" aria-label="Verification checks">
        <thead>
          <tr>
            <th className="label">Check</th>
            <th className="label">State</th>
            {v.causes ? <th className="label">Cause</th> : null}
            {v.fold ? <th className="label">Record</th> : null}
          </tr>
        </thead>
        <tbody>
          {v.rows.map((x) => (
            <Row key={x.c.id} x={x} causes={v.causes} records={!!v.fold} />
          ))}
        </tbody>
      </table>
      {v.fold ? (
        <Fold at="checks/records" summary={T(v.fold.summary)}>
          <dl className="prover-said">
            {v.fold.items.map((x) => (
              <Item key={x.id} x={x} />
            ))}
            <Earlier list={captured(c, [17])} />
          </dl>
          <ReadFrom path={v.fold.record} />
        </Fold>
      ) : (
        <NoRecord what="record or trial" />
      )}
    </Sec>
  );
}
