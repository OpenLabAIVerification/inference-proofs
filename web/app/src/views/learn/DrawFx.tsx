/* What stands under and over the drawing for a step: the times under the parts they measure (and the same times as a
   list, which the style sheet shows where two would meet), the replies one proof covers, what a check alters and its
   caption, the cross over what it takes away, the line of the fidelity check's agreement, the verifier's answer. */
import type { Place } from './draw';
import type { Fx } from './drawModel';
import { Figure } from './Figure';

function Time({ p }: { p: Place }) {
  return (
    <>
      <Figure text={p.fig} />
      <span>
        {p.lab}
        {p.lab2 ? <small>{p.lab2}</small> : null}
      </span>
    </>
  );
}

export function DrawFx({ places, ptag, fx }: { places: readonly Place[]; ptag: string; fx: Fx | null }) {
  return (
    <div className="learn-fx">
      {places.length ? (
        <>
          {places.map((pl, n) => (
            <div key={pl.at} className="learn-pf" data-s={n + 1}>
              <Time p={pl} />
            </div>
          ))}
          <div className="learn-pfl">
            {places.map((pl) => (
              <p key={pl.at}>
                <Time p={pl} />
              </p>
            ))}
          </div>
        </>
      ) : null}
      {ptag ? <div className="learn-altlab is-pt">{ptag}</div> : null}
      {fx?.alt === 'model' ? (
        <i className="learn-alt is-m">
          <u />
        </i>
      ) : null}
      {fx?.strike ? (
        <svg className="learn-strike" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
          <path d="M0 0L1 1M1 0L0 1" stroke="#fff" strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </svg>
      ) : null}
      {fx?.caption ? <div className="learn-altlab is-lb">{fx.caption}</div> : null}
      {fx?.alt === 'model' || fx?.alt === 'prompt' ? <i className="learn-altln" /> : null}
      {fx?.lead ? <div className="learn-altlab is-fd">{fx.lead}</div> : null}
      {fx?.verdict ? <div className="learn-verdict">{fx.verdict}</div> : null}
    </div>
  );
}
