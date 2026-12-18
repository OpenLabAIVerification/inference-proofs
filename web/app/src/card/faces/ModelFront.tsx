/* The front of a model's card, the inverse print (ink everywhere, the figure on bare stock): what serving one reply
   costs in held GPU-seconds, the provers run on it by standing, its standard copies. */
import type { Rung } from '../../data/ip';
import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import { type ListGroup, modelFront, type ServingLead } from '../model/rung';
import { Roll } from '../Roll';
import { Foot } from './Foot';
import { Name } from './Name';
import type { Print } from './Part';

function Lead({ lead }: { lead: ServingLead }) {
  if (lead.at === 'nil')
    return (
      <>
        <span className={cx('ipc-lab ipc-fitted', vars({ '--cs': lead.fit }))}>
          {lead.cause ? `${lead.label}: ${lead.cause}` : lead.label}
        </span>
        <span className={cx('ipc-lead is-nil is-last', vars({ '--ls': lead.size }))} data-k="lead">
          {lead.words}
        </span>
      </>
    );
  return (
    <>
      <span className="ipc-lab">{lead.label}</span>
      <span className={cx('ipc-lead is-last', vars({ '--ls': lead.size }))}>
        <Roll t={lead.numeral} />
        <small>{lead.unit}</small>
      </span>
    </>
  );
}

function Group({ group }: { group: ListGroup }) {
  return (
    <>
      <span className="ipc-lh ipc-lab">{group.word}</span>
      {group.rows.map((r) => (
        <span key={r.id} className="ipc-li">
          <span className="ipc-cn ipc-d">{r.name}</span>
          <span className={r.nil ? 'ipc-lv is-nil' : 'ipc-lv'}>{r.value}</span>
        </span>
      ))}
    </>
  );
}

export function ModelFront({ p, r }: { p: Print; r: Rung }) {
  const f = modelFront(r);
  return (
    <>
      <span className="ipc-kind ipc-lab">{f.kind}</span>
      <span className="ipc-id">
        <Name p={p} name={f.name} />
        <span className="ipc-on">
          <span className="ipc-onl ipc-d">{f.params}</span>
          <span className="ipc-d">{f.count}</span>
        </span>
      </span>
      <span className="ipc-field">
        <Lead lead={f.lead} />
      </span>
      <span className="ipc-list">
        {f.groups.map((g) => (
          <Group key={g.word} group={g} />
        ))}
        {f.more ? (
          <span className="ipc-li is-more">
            <span className="ipc-cn ipc-d">{f.more}</span>
          </span>
        ) : null}
        {f.copies ? <Group group={f.copies} /> : null}
      </span>
      <Foot p={p} right="" date={false} />
    </>
  );
}
