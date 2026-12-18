/* Cost's log-scale drawing (drawings.ts): tokens per second, proved and served, the two figures on one decimal point
   (STANDARD.md §4.2 #10, #11). */

import { Svg, T } from './bits';
import type { Ctx } from './ctx';
import { type RateRow, tokensView } from './drawings';
import { Axis, Grid, MarkSq } from './Plot';
import { pc, type Tick } from './scale';

function Rate({ x, unit, ticks }: { x: RateRow; unit: string; ticks: readonly Tick[] | null }) {
  return (
    <div className={x.solid ? 'prover-rate is-me' : 'prover-rate'}>
      <p className="d">{x.key}</p>
      <p className="prover-rate-f">
        {x.fig ? (
          <span className="fig is-m">
            <b className="prover-whole">
              {x.fig.room.map((r) => (
                <span key={r.key} aria-hidden="true">
                  {r.w}
                </span>
              ))}
              <span>{x.fig.whole}</span>
            </b>
            {x.fig.frac ? <b>{x.fig.frac}</b> : null}
            <i>{unit}</i>
          </span>
        ) : (
          <span className="fig is-nil">
            <b>not measured</b>
          </span>
        )}
      </p>
      {x.plot && ticks ? (
        <Svg h={52} label={x.plot.label}>
          <rect
            className="prover-gap"
            x={pc(x.plot.gap[0])}
            y="0"
            width={pc(x.plot.gap[1] - x.plot.gap[0])}
            height="52"
          />
          <Grid ticks={ticks} h={52} />
          <MarkSq x={x.plot.at} y={26} solid={x.solid} />
        </Svg>
      ) : (
        <span />
      )}
    </div>
  );
}

export function TokensBlock({ c }: { c: Ctx }) {
  const v = tokensView(c);
  const ticks = v.scale?.ticks ?? null;
  return (
    <div className="prover-block prover-rates">
      <p className="prover-cap">
        <span className="label">Tokens per second</span>
        {ticks ? (
          <span className="label">
            <span className="u">tokens/s</span>
            {T(` per ${v.on}, log scale`)}
          </span>
        ) : null}
      </p>
      {ticks ? (
        <div className="prover-rate is-axis">
          <span />
          <span />
          <Axis ticks={ticks} words={`tokens per second per ${v.on}, log scale`} />
        </div>
      ) : null}
      {v.rows.map((x) => (
        <Rate key={x.key} x={x} unit={v.unit} ticks={ticks} />
      ))}
      {v.foot ? <p className="prover-sub prover-foot-note">{T(v.foot)}</p> : null}
    </div>
  );
}
