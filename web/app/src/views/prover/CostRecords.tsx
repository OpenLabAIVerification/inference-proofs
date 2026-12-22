/* Cost, one fold down (records.ts): how the figures were taken (Conditions.tsx), the replies served at once, and each
   figure's record. */

import { cx } from '../../lib/cx';
import { Rec, Svg, T } from './bits';
import { Bare, Conditions } from './Conditions';
import type { Ctx } from './ctx';
import { ladder, records } from './records';
import { pc } from './scale';

function Ladder({ c }: { c: Ctx }) {
  const v = ladder(c);
  if (!v) return null;
  return (
    <>
      <h3 className="d prover-h4">{T(v.head)}</h3>
      <table className="prover-table prover-ladder" aria-label="Serving throughput by concurrency">
        <thead>
          <tr>
            <th className="label n">Concurrent requests</th>
            <th className="label n">
              Rate<span>replies/GPU-s</span>
            </th>
            <th />
          </tr>
        </thead>
        <tbody>
          {v.loads.map((l) => (
            <tr key={l.key} className={l.full ? 'is-full' : undefined}>
              <td className="n data">
                {T(l.n)}
                {l.full ? <span className="prover-sub">full load</span> : null}
              </td>
              <td className="n data">{l.rate}</td>
              <td>
                <Svg h={14} label={l.w ? `${l.rate} replies per GPU-second` : l.rate}>
                  <rect className={cx('prover-grow', l.full && 'is-white')} x="0" y="2" width={pc(l.w)} height="10" />
                </Svg>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Records({ c }: { c: Ctx }) {
  const list = records(c);
  if (!list) return null;
  return (
    <>
      <h3 className="d prover-h4">Recorded metrics</h3>
      <div className="prover-scroll scroll">
        <table className="prover-table prover-rec prover-stack" aria-label="Recorded metrics">
          <thead>
            <tr>
              <th className="label">Figure</th>
              <th className="label n">Value</th>
              <th className="label">Unit</th>
              <th className="label">Range</th>
              <th className="label n">n</th>
              <th className="label">Scope</th>
              <th className="label">Grade</th>
              <th className="label">Record</th>
            </tr>
          </thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.key}>
                <th scope="row">{T(r.name)}</th>
                <td className="n data" data-l="Value">
                  {r.n ?? <span className="muted">{T(r.nil)}</span>}
                </td>
                <td className="muted" data-l="Unit">
                  {r.unit}
                </td>
                <td className="muted data" data-l="Range">
                  {r.range ? T(r.range) : ''}
                </td>
                <td className="n data" data-l="n">
                  {r.count}
                </td>
                <td className="muted" data-l="Scope">
                  {T(r.scope)}
                </td>
                <td className="muted" data-l="Grade">
                  {T(r.grade)}
                </td>
                <td data-l="Record">{r.source ? <Rec path={r.source} label={`record of ${r.name}`} /> : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function CostRecords({ c }: { c: Ctx }) {
  return (
    <>
      {c.row && c.vr ? <Conditions c={c} /> : <Bare c={c} />}
      <Ladder c={c} />
      <Records c={c} />
    </>
  );
}
