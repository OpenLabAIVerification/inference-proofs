/* The back of the card of a system not run: why, how many share the reason, then the cited fact (when the site's view
   of the board is loaded) or the others not run for the same reason. */
import type { NotRun } from '../../data/ip';
import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import { notRunBack } from '../model';
import type { NotRunBackView } from '../model/notrun';
import { Foot } from './Foot';
import { Lines } from './Lines';
import { Name } from './Name';
import type { Print } from './Part';

function Told({ told }: { told: NotRunBackView['told'] }) {
  if (told.at === 'cited') {
    const c = told.cited;
    return (
      <>
        <span className={c.density === 'plain' ? 'ipc-fact' : `ipc-fact is-${c.density}`}>{c.words}</span>
        <span className="ipc-src">{c.at ? `Source: ${c.at}` : '\u00a0'}</span>
      </>
    );
  }
  return (
    <span className="ipc-list">
      {told.names.length ? <span className="ipc-lh ipc-lab">Same reason</span> : null}
      {told.names.map((n) => (
        <span key={n.id} className="ipc-li">
          <span className="ipc-cn ipc-d">{n.name}</span>
        </span>
      ))}
      {told.more ? (
        <span className="ipc-li is-more">
          <span className="ipc-cn ipc-d">{told.more}</span>
        </span>
      ) : null}
    </span>
  );
}

export function NotRunBack({ p, d }: { p: Print; d: NotRun }) {
  const b = notRunBack(p.w, d);
  return (
    <>
      <span className="ipc-bh">
        <Name p={p} name={b.name} />
        <span className="ipc-on">
          <span className="ipc-chip is-hollow">Not run</span>
        </span>
      </span>
      <span className="ipc-field">
        <span className="ipc-lab">Reason</span>
        <span className={cx('ipc-why', vars({ '--ls': b.why.size }))}>
          <span>
            <Lines lines={b.why.lines} />
          </span>
        </span>
        <span className="ipc-lab">{b.count}</span>
      </span>
      <Told told={b.told} />
      <Foot p={p} right="" date={false} />
    </>
  );
}
