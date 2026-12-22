/* Cost: what a reply costs in held GPU-seconds beside serving it, by the two ways to use the prover: prove a reply
   another engine wrote (STANDARD.md §4.2 #3, #5), or let the prover write it too (#1, #4). Each way is one drawing to
   scale, serving over it. Then what comes with a proof: its size, its check, its batch, the one-time work. How each
   figure was taken, with its range, stands under Details. */
import type { ReactNode } from 'react';
import { deepDive } from '../../app/addr';
import { val } from '../../card/model';
import type { Figure } from '../../data/ip';
import { A } from '../../frame/link';
import { cx } from '../../lib/cx';
import { F, FigOf, Svg, T, Term } from './bits';
import { type CostView, costView, type Way } from './costing';
import type { Ctx } from './ctx';
import { type Kind, num } from './figures';
import { Sec, useLit } from './Sec';
import { SecHead } from './SecHead';
import { pc } from './scale';

function Line({ name, o, children }: { name: string; o: Figure | null; children: ReactNode }) {
  return (
    <div className="prover-way-l">
      <p>{T(name)}</p>
      {children}
      <p className="prover-way-v">
        <FigOf o={o} kind="gpus" />
      </p>
    </div>
  );
}

function WayFig({ w, served }: { w: Way; served: Figure | null }) {
  const lit = useLit();
  return (
    <div className={cx('prover-way', w.lead && 'is-lead', lit(w.part) && 'is-lit')} data-part={w.part}>
      <div className="prover-way-h">
        <h3 className="h3">{T(w.name)}</h3>
        <p className="prover-way-x">
          {w.x == null ? (
            <FigOf o={w.multiple} kind="x" cls="is-m" />
          ) : (
            <F n={w.x} u="×" cls={w.lead ? 'is-l' : 'is-m'} />
          )}
          {w.x == null ? null : <span className="label">the cost of serving it</span>}
        </p>
      </div>
      <Line name="Serve" o={served}>
        <Svg h={26} label="Serving one reply, to scale">
          {w.scale ? <rect className="prover-way-s" x="0" y="3" width={pc(w.scale.served)} height="20" /> : null}
        </Svg>
      </Line>
      <Line name={w.does} o={w.seconds}>
        <Svg h={26} label={`${w.does}, to scale`}>
          {w.scale ? (
            <>
              <rect className="prover-grow is-ink" x="0" y="3" width={pc(w.scale.proving)} height="20" />
              {w.scale.writing ? (
                <rect
                  className="prover-way-g"
                  fill="url(#prover-h-gen)"
                  x={pc(w.scale.proving)}
                  y="3.5"
                  width={pc(w.scale.writing)}
                  height="19"
                />
              ) : null}
              {w.scale.ticks.map((t) => (
                <line key={t} className="prover-way-t" x1={pc(t)} x2={pc(t)} y1="3" y2="23" />
              ))}
            </>
          ) : null}
        </Svg>
      </Line>
      {w.note ? <p className="prover-note">{T(w.note)}</p> : null}
    </div>
  );
}

function Tile({
  name,
  o,
  kind,
  unit,
  sub,
  part,
}: {
  name: ReactNode;
  o: Figure | null;
  kind: Kind;
  unit?: string;
  sub: string;
  part: string;
}) {
  const lit = useLit();
  const v = val(o);
  return (
    <div className={cx('prover-tile', lit(part) && 'is-lit')} data-part={part}>
      <p className="label">{name}</p>
      <p className="prover-cell-fig">
        {v == null || !unit ? <FigOf o={o} kind={kind} cls="is-m" /> : <F n={num(v, kind)} u={unit} cls="is-m" />}
      </p>
      <p className="prover-sub">{T(sub)}</p>
    </div>
  );
}

function Batch({ v }: { v: CostView }) {
  const lit = useLit();
  return (
    <div className={cx('prover-tile', lit('replies-per-proof') && 'is-lit')} data-part="replies-per-proof">
      <p className="label">Proved together</p>
      <p className="prover-cell-fig">
        <F n={v.batch.n} u={v.batch.unit} cls="is-m" />
      </p>
      <p className="prover-sub">in one proof</p>
    </div>
  );
}

export function Cost({ c }: { c: Ctx }) {
  const { s } = c;
  const v = costView(c);
  return (
    <Sec k="cost">
      <SecHead
        id={s.id}
        k="cost"
        name="What does it cost?"
        meta={<p className="prover-line">{T(`GPU-seconds for one ${v.model} reply. Bars are to scale.`)}</p>}
      />
      {v.ways.map((w) => (
        <WayFig key={w.part} w={w} served={s.rungRef.serving.seconds} />
      ))}
      <div className="prover-tiles4">
        <Tile name="Check a reply" o={s.verify_s} kind="s" sub="on CPUs only" part="verify-time" />
        <Tile name="Proof size" o={s.proof_bytes} kind="mb" sub="per reply" part="proof-size" />
        <Batch v={v} />
        <Tile
          name={<Term word="one-time work">One-time setup</Term>}
          o={s.once.seconds}
          kind="gpus"
          sub="before the first reply"
          part="one-time"
        />
      </div>
      <p className="prover-taken">
        {T(v.taken)}
        <A className="lnk" href={deepDive(s.id, 'cost')}>
          Ranges and records
        </A>
      </p>
    </Sec>
  );
}
