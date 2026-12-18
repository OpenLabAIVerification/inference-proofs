/* The drawing under Fidelity's criterion (grading.ts agreementBars): top-token agreement at fresh positions, the prover
   among the copies and the two thresholds, highest first, on 0 to 100 %. */

import { cx } from '../../lib/cx';
import { Svg, T, Term } from './bits';
import type { Ctx, VGlyph } from './ctx';
import { count, sig } from './figures';
import { agreementBars } from './grading';
import { pc } from './scale';

export function AgreementBars({ c, g }: { c: Ctx; g: VGlyph }) {
  const m = agreementBars(c, g);
  if (!m) return null;
  return (
    <figure className="prover-bars">
      <figcaption className="label">{T(m.caption)}</figcaption>
      {m.bars.map((r) => {
        const v = pc(r.v / m.max);
        return (
          <div key={r.key} className={`prover-bar is-${r.kind}`}>
            <span className="prover-bar-l">
              {T(r.label)}
              {r.bar ? (
                <>
                  {', '}
                  <Term word="bar">the bar</Term>
                </>
              ) : null}
            </span>
            <span className="prover-bar-v data">{sig(r.v)} %</span>
            <Svg h={16} label={`${sig(r.v)} %`}>
              {r.kind === 'need' ? (
                <>
                  <line className="prover-need" x1={v} x2={v} y1="0" y2="16" />
                  <line className="prover-need-l" x1="0" x2={v} y1="8" y2="8" />
                </>
              ) : (
                <rect className={cx('prover-grow', r.kind === 'me' && 'is-ink')} x="0" y="3" width={v} height="10" />
              )}
            </Svg>
          </div>
        );
      })}
      <p className="prover-bars-ends data">
        <span>0</span>
        <span>{T(`${count(m.max)} %`)}</span>
      </p>
    </figure>
  );
}
