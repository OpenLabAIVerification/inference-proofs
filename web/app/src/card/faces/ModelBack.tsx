/* The back of a model's card: how many tokens serving writes per GPU-second, on what, the rows of serving, then the
   standard copies not printed on the front, or the model's full name. */
import type { Rung } from '../../data/ip';
import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import { COPIES } from '../model';
import { modelBack, type ServingLead, type ServingRow } from '../model/rung';
import { Roll } from '../Roll';
import { Foot } from './Foot';
import { Name } from './Name';
import type { Print } from './Part';

function Lead({ lead }: { lead: ServingLead }) {
  if (lead.at === 'nil')
    return (
      <>
        <span className="ipc-lab">{lead.label}</span>
        <span className={cx('ipc-lead is-nil', vars({ '--ls': lead.size }))}>{lead.words}</span>
        <span className={cx('ipc-lab ipc-fitted', vars({ '--cs': lead.fit }))}>{lead.cause}</span>
      </>
    );
  return (
    <>
      <span className="ipc-lab">{lead.label}</span>
      <span className={cx('ipc-lead', vars({ '--ls': lead.size }))}>
        <Roll t={lead.numeral} />
      </span>
      <span className={cx('ipc-lab ipc-fitted', vars({ '--cs': lead.fit }))}>{lead.after}</span>
    </>
  );
}

function Row({ row }: { row: ServingRow }) {
  const v = row.value;
  return (
    <span className="ipc-row">
      <span className="ipc-rk ipc-d">{row.k}</span>
      {v.at === 'nil' ? (
        <span className="ipc-rv is-nil">{v.words}</span>
      ) : (
        <span className="ipc-rv">
          {v.numeral}
          {v.unit ? <small>{v.unit}</small> : null}
        </span>
      )}
    </span>
  );
}

export function ModelBack({ p, r }: { p: Print; r: Rung }) {
  const b = modelBack(r);
  return (
    <>
      <span className="ipc-bh">
        <Name p={p} name={b.name} />
        <span className="ipc-on">
          <span className="ipc-onl ipc-d">{b.line}</span>
        </span>
      </span>
      <span className="ipc-field is-b">
        <Lead lead={b.lead} />
      </span>
      <span className="ipc-rows">
        {b.rows.map((row) => (
          <Row key={row.k} row={row} />
        ))}
        {b.copies.length ? (
          <>
            <span className="ipc-lh ipc-lab">{COPIES}</span>
            {b.copies.map((row) => (
              <Row key={row.k} row={row} />
            ))}
          </>
        ) : (
          <span className="ipc-row">
            <span className="ipc-rk ipc-d">{b.model}</span>
          </span>
        )}
      </span>
      <Foot p={p} right="" date={false} />
    </>
  );
}
