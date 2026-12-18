/* Fidelity (agreement.ts): the share of same tokens, this prover among the copies; the cells (the proved copy, the
   Fidelity check, KL to the original weights); and one fold down, the copies and the sources. */
import type { ReactNode } from 'react';
import { term as termAddr } from '../../app/addr';
import { A } from '../../frame/link';
import { Mark } from '../../frame/pieces';
import { cx } from '../../lib/cx';
import { type FidPlot, type FidRow, fidelityView } from './agreement';
import { F, Svg, T, Term } from './bits';
import { CopiesFold } from './CopiesFold';
import type { Ctx } from './ctx';
import { Fold } from './Fold';
import { Axis, Grid, MarkSq } from './Plot';
import { Sec, useLit } from './Sec';
import { SecHead } from './SecHead';
import type { Tick } from './scale';

/* this prover's row with no share: not measured (and why, when no share is stored for this model) */
function NilRow({ name, sub }: { name: string; sub: ReactNode }) {
  const lit = useLit();
  return (
    <div className={cx('prover-fid is-me', lit('fidelity') && 'is-lit')} data-part="fidelity">
      <p className="d">{T(name)}</p>
      <p className="prover-fid-v">
        <span className="fig is-nil">
          <b>not measured</b>
        </span>
      </p>
      {sub}
    </div>
  );
}
function Row({ x, ticks }: { x: FidRow; ticks: readonly Tick[] }) {
  const lit = useLit();
  const part = x.me ? 'fidelity' : undefined;
  return (
    <div className={cx('prover-fid', x.me && 'is-me', lit(part) && 'is-lit')} data-part={part}>
      <p className={x.me ? 'd' : 'prover-fid-n'}>
        {x.term == null ? (
          T(x.name)
        ) : (
          <A className="term" href={termAddr(x.term)}>
            {T(x.name)}
          </A>
        )}
      </p>
      <p className="prover-fid-v">
        <F n={x.v} u="%" cls={x.me ? 'is-m' : ''} />
      </p>
      <Svg h={36} label={`${x.name}: ${x.v} % top-token agreement`}>
        <Grid ticks={ticks} h={36} />
        <line className="prover-dots" x1="0" x2="100%" y1="18" y2="18" />
        <MarkSq x={x.at} y={18} solid={x.me} size={x.me ? 13 : 11} />
      </Svg>
    </div>
  );
}
function Shares({ p, name }: { p: FidPlot; name: string }) {
  if (!p.scale)
    return <NilRow name={name} sub={<span className="prover-sub">no top-token pass stored for this model</span>} />;
  const { ticks } = p.scale;
  return (
    <>
      <div className="prover-fid is-axis">
        <span />
        <span />
        <Axis ticks={ticks} words="top-token agreement, percent" />
      </div>
      {p.rows.map((x) => (
        <Row key={x.key} x={x} ticks={ticks} />
      ))}
      {p.nil ? <NilRow name={name} sub={<span />} /> : null}
    </>
  );
}

/* cells on shared rows: a name on two lines moves every value together */
function Four({ label, part, children }: { label: ReactNode; part?: string; children: ReactNode }) {
  const lit = useLit();
  return (
    <div className={cx('prover-cell', lit(part) && 'is-lit')} data-part={part}>
      <p className="label">{label}</p>
      <div className="prover-cell-b">{children}</div>
    </div>
  );
}

export function Fidelity({ c }: { c: Ctx }) {
  const { s, row, vr } = c;
  const v = fidelityView(c);
  const { check, kl } = v.cells;
  return (
    <Sec k="fidelity">
      <SecHead id={s.id} k="fidelity" name="Fidelity" />
      <div className="prover-block prover-fids">
        <p className="prover-cap">
          <span className="label">
            Token match
            {T(`: top-token agreement${v.n ? ', ' : ''}`)}
            {v.n ? (
              <>
                <span className="u">n</span>
                {T(` = ${v.n} prompts`)}
              </>
            ) : null}
          </span>
          {v.interval ? <span className="label">{T(v.interval)}</span> : null}
        </p>
        <Shares p={v.plot} name={s.name} />
      </div>
      <div className="prover-block prover-four">
        <Four label={<Term word="proved">Proved copy</Term>}>
          <p className="prover-lead">{T(v.cells.proved)}</p>
        </Four>
        <Four label="Fidelity check" part="check:fidelity">
          <p className="prover-lead">
            <Mark word={check.word} ink={check.ink} />
          </p>
          <dl className="prover-pairs is-ends">
            <div>
              <dt>{T(s.name)}</dt>
              <dd>
                {check.me == null ? (
                  <span className="muted">not measured</span>
                ) : (
                  <>
                    <b className="data">{check.me}</b> <span className="muted">%</span>
                  </>
                )}
              </dd>
            </div>
            {check.bar == null ? null : (
              <div>
                <dt>pass bar</dt>
                <dd>
                  <b className="data">{check.bar}</b> <span className="muted">%</span>
                </dd>
              </div>
            )}
          </dl>
          <p className="prover-note">top-token agreement at fresh positions</p>
        </Four>
        {kl ? (
          <Four label="KL to the reference">
            <p className="prover-lead">
              <span className="prover-nw">
                <b className="data">{kl.n}</b> <span className="muted">{kl.unit}</span>
              </span>
            </p>
            {kl.count ? <p className="prover-sub">{T(`n = ${kl.count}`)}</p> : null}
            {kl.note ? <p className="prover-note">{T(kl.note)}</p> : null}
          </Four>
        ) : null}
      </div>
      {row && vr ? (
        <Fold at="fidelity/copies" summary={T(v.summary)}>
          <CopiesFold c={c} />
        </Fold>
      ) : null}
    </Sec>
  );
}
