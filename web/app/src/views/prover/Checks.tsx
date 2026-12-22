import { Cell, checkInk, checkWord } from '../../frame/pieces';
import { NoRecord, ReadFrom, Rec, T } from './bits';
import { Earlier } from './Conditions';
import { type CheckFold, type CheckRow, checksView } from './checkList';
import type { Ctx } from './ctx';
import { captured } from './records';
import { useLit } from './Sec';

function Row({ x }: { x: CheckRow }) {
  const lit = useLit();
  const part = `check:${x.c.id}`;
  return (
    <li data-part={part} className={lit(part) ? 'is-lit' : undefined}>
      <Cell ink={checkInk(x.c)} />
      <span>{T(x.name)}</span>
      {x.c.state === 'held' ? (
        <span className="sr">passed</span>
      ) : (
        <b>{`${checkWord(x.c)}${x.cause ? `: ${x.cause.words}` : ''}`}</b>
      )}
      {x.note ? <span className="prover-sub">{T(x.note)}</span> : null}
    </li>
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

/* the six checks on one line, each with its state; a cause where one has not passed */
export function CheckLine({ c }: { c: Ctx }) {
  const v = checksView(c);
  return (
    <ul className="prover-cks" aria-label="Our checks">
      <li className="label" aria-hidden="true">
        Our checks
      </li>
      {v.rows.map((x) => (
        <Row key={x.c.id} x={x} />
      ))}
    </ul>
  );
}

/* their records and trials, one fold down */
export function CheckRecords({ c }: { c: Ctx }) {
  const v = checksView(c);
  if (!v.fold) return <NoRecord what="record or trial" />;
  return (
    <>
      <dl className="prover-said">
        {v.fold.items.map((x) => (
          <Item key={x.id} x={x} />
        ))}
        <Earlier list={captured(c, [17])} />
      </dl>
      <ReadFrom path={v.fold.record} />
    </>
  );
}
