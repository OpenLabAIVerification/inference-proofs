/* Cost (costing.ts): one-time work and one more proved reply in held GPU-seconds (STANDARD.md §4.2 #1 to #8); cost to
   scale, one reply enlarged in its parts (and the three parts' figures); tokens per second; time to check, proof size;
   and one fold down, held time, hardware and how the figures were taken (§4.6). */
import { Fragment, type ReactNode } from 'react';
import type { Figure } from '../../data/ip';
import { cx } from '../../lib/cx';
import { Eq, FigOf, Rec, T, Term } from './bits';
import { CostFold } from './CostFold';
import { costView } from './costing';
import type { Ctx } from './ctx';
import { Fold } from './Fold';
import { type Kind, span } from './figures';
import { OnceDrawing } from './OnceDrawing';
import { TokensBlock } from './Rates';
import { Sec, useLit } from './Sec';
import { SecHead } from './SecHead';

/* one figure with its name, its n and range, and a note: the unit of the data sheet */
function Cell({
  label,
  o,
  kind,
  size = 'is-m',
  part,
  sub,
  eq,
  note,
}: {
  label: ReactNode;
  o: Figure | null | undefined;
  kind: Kind;
  size?: string;
  part?: string;
  sub?: string;
  eq?: ReactNode;
  note?: ReactNode;
}) {
  const lit = useLit();
  const sb = sub ?? span(o, kind);
  return (
    <div className={cx('prover-cell', lit(part) && 'is-lit')} data-part={part}>
      <p className="label">{label}</p>
      <p className="prover-cell-fig">
        <FigOf o={o} kind={kind} cls={size} />
      </p>
      {eq}
      {sb ? <p className="prover-sub">{T(sb)}</p> : null}
      {note ? <p className="prover-note">{note}</p> : null}
    </div>
  );
}
const Key = ({ cls, children }: { cls: string; children: ReactNode }) => (
  <>
    <i className={cls} />
    {children}
  </>
);
export function Cost({ c }: { c: Ctx }) {
  const { s } = c;
  const r = s.rungRef;
  const v = costView(c);
  return (
    <Sec k="cost">
      <SecHead
        id={s.id}
        k="cost"
        name="Cost"
        meta={
          <p className="prover-line">
            <Term word="further reply">further reply</Term>
            {T(v.covers)}
          </p>
        }
      />
      <div className="prover-block prover-two">
        <Cell
          label="One-time work"
          o={s.once.seconds}
          kind="gpus"
          size="is-l"
          part="one-time"
          note={
            v.setups ? (
              <>
                {T(v.setups.words)}
                {v.setups.list.map((u, i) => (
                  <Fragment key={u.key}>
                    {i ? ', ' : null}
                    <Rec path={u.record}>
                      <b className="data">{u.seconds}</b> GPU-s
                    </Rec>
                  </Fragment>
                ))}
              </>
            ) : null
          }
        />
        <Cell
          label={<Term word="further reply">Further reply</Term>}
          o={s.total_s}
          kind="gpus"
          size="is-l"
          part="total"
          eq={<Eq o={s.total_x} />}
        />
      </div>
      <div className="prover-block prover-scale-fig">
        <OnceDrawing c={c} />
        <div className="prover-three">
          <Cell
            label={<Key cls="prover-key is-served">served</Key>}
            o={r.serving.seconds}
            kind="gpus"
            sub={v.servedSub}
          />
          <Cell
            label={<Key cls="prover-key is-solid">proving</Key>}
            o={s.proving_s}
            kind="gpus"
            part="proving"
            eq={<Eq o={s.proving_x} />}
          />
          <Cell
            label={
              <Key cls="prover-key is-gen">
                <Term word="generation">generation</Term>
              </Key>
            }
            o={s.generation_s}
            kind="gpus"
          />
        </div>
        {v.routes ? <p className="prover-prose prover-routes">{T(v.routes)}</p> : null}
      </div>
      <TokensBlock c={c} />
      <div className="prover-block prover-tiles">
        <Cell
          label="Verify time"
          o={s.verify_s}
          kind="s"
          part="verify-time"
          note={v.verifyNote ? T(v.verifyNote) : null}
        />
        <Cell
          label="Proof size"
          o={s.proof_bytes}
          kind="mb"
          part="proof-size"
          note={v.sizeNote || v.inputsNote ? T([v.sizeNote, v.inputsNote].filter(Boolean).join(' ')) : null}
        />
      </div>
      <Fold at="cost/hardware" summary={T(v.summary)}>
        <CostFold c={c} />
      </Fold>
    </Sec>
  );
}
