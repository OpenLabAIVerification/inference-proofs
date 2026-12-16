/* The back of a prover's card: the same sheet, the other figure (generating and proving a reply, against serving it,
   STANDARD.md §4.2 #4, the figure the order ranks by), the replies a proof covers and the one-time work in held GPU-seconds, our six
   checks, the imprint. A changed pin is named on the standing's line, so the sheet is laid out the same on every back. */
import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import { check, type Sys } from '../model';
import { type ProverBackView, proverBack } from '../model/prover';
import { Chip } from './Chip';
import { Commit } from './Commit';
import { Field } from './Field';
import { Figs } from './Figs';
import { Foot } from './Foot';
import { Name } from './Name';
import { Part, type Print } from './Part';

function Checks({ p, list }: { p: Print; list: ProverBackView['checks'] }) {
  return (
    <Part p={p} name="checks" className="ipc-crit" k="chk">
      <span className="ipc-lab ipc-ch">{list.head}</span>
      {list.rows.map((c) => (
        <Part key={c.id} p={p} name={check(c)} className="ipc-cr">
          <span className="ipc-cn ipc-d">{c.name}</span>
          <span className="ipc-det ipc-d is-long">{c.long}</span>
          <span className="ipc-det ipc-d is-mid is-short">{c.short}</span>
          <i className={`ipc-cell ${c.ink}`} />
        </Part>
      ))}
    </Part>
  );
}

export function ProverBack({ p, s }: { p: Print; s: Sys }) {
  const b = proverBack(p.w, s, p.size);
  const st = b.standing;
  return (
    <>
      <span className="ipc-bh ipc-id">
        <Name p={p} name={b.name} />
        <span className="ipc-on">
          {b.pin ? (
            <Part p={p} name="pin" className={cx('ipc-pin', vars({ '--cs': b.pin.size }))}>
              {b.pin.text}
            </Part>
          ) : null}
          <Part p={p} name="standing" className="ipc-stc" k="st">
            <Chip passed={st.passed} word={st.word} />
          </Part>
        </span>
      </span>
      <Field p={p} part="total" k="total" back passed={st.passed} sentence={b.total} model={b.on} />
      <Figs p={p} row={b.figs} two />
      <Checks p={p} list={b.checks} />
      <Foot
        p={p}
        date={false}
        right={
          <>
            <span className="ipc-repo">{`${b.repo} `}</span>
            <Commit commit={b.commit} />
          </>
        }
      />
    </>
  );
}
