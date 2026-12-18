/* A row of figures, three or two: a value and its name each, at the one size of the row (--fs). A value that changes
   on a card already drawn rolls to its new numeral. A figure missing says so in its
   place. */

import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import type { Fig, FigRow } from '../model/row';
import { Roll } from '../Roll';
import { Part, type Print } from './Part';

function Figure({ p, fig }: { p: Print; fig: Fig }) {
  const v = fig.value;
  if (v.at === 'nil')
    return (
      <Part p={p} name={fig.part} className="ipc-fig" k={fig.k}>
        <span className={cx('ipc-v is-nil', vars({ '--nw': v.size }))}>{v.words}</span>
        <span className="ipc-fl">{fig.label}</span>
      </Part>
    );
  return (
    <Part p={p} name={fig.part} className="ipc-fig">
      <span className="ipc-v">
        <Roll t={v.numeral} />
        {v.unit ? <small>{v.unit}</small> : null}
      </span>
      <span className="ipc-fl">{fig.label}</span>
    </Part>
  );
}

export function Figs({ p, row, two }: { p: Print; row: FigRow; two: boolean }) {
  return (
    <span className={cx('ipc-figs', two && 'is-2', vars({ '--fs': row.size }))}>
      {row.items.map((f) => (
        <Figure key={f.k} p={p} fig={f} />
      ))}
    </span>
  );
}
