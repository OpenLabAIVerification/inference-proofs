/* GPU time to scale (drawings.ts onceView): the one-time work, then one tick a reply up to the reply after which it is
   a set share of the total; the first reply's tick in the model's ink, and from it a projection in that ink that widens
   to the whole width, where the same reply lies enlarged, in its parts. Each part has the fill of its figure's key
   (proving the ink, writing hatched, serving a white tick): the colour leads to the figure, no line does. */
import type { ReactNode } from 'react';
import { Svg, T } from './bits';
import type { Ctx } from './ctx';
import { type OnceScale, type OnceWords, onceView, type Reply } from './drawings';
import { pc } from './scale';

/* the strip, the projection under it, the enlarged reply (px) */
const H = 40;
const Z = 56;
/* the caption's baseline over the enlarged reply, and the height of its capitals (px) */
const CAP_B = 12;
const CAP_H = 10;
/* the middle of the projection at the caption's top (a, b: the tick's edges, shares of the width): the caption stands
   inside it whatever the tick's place */
function capMid(a: number, b: number): number {
  const f = (Z - CAP_B - CAP_H) / Z;
  return (a * (1 - f) + b + (1 - b) * f) / 2;
}
const R = 28;
/* the served tick stands this far above and below the reply */
const OUT = 6;

/* one reply in its parts, its top at y */
function Parts({ reply, y }: { reply: Reply; y: number }) {
  return (
    <g>
      <rect className="prover-part is-frame" x="0" y={y + 0.5} width="100%" height={R - 1} />
      {reply.prov != null ? (
        <rect className="prover-part is-ink" x="0" y={y} width={pc(reply.prov)} height={R} />
      ) : null}
      {reply.gen ? (
        <rect
          className="prover-part is-gen"
          x={pc(reply.gen.x)}
          y={y + 0.5}
          width={pc(reply.gen.w)}
          height={R - 1}
          fill="url(#prover-h-gen)"
        />
      ) : null}
      {reply.served ? (
        <rect className="prover-part is-served" x="0" y={y - OUT} width="2" height={R + 2 * OUT} />
      ) : null}
    </g>
  );
}

/* the projection from the first reply's tick (a to b, shares of the width) to the whole width: drawn in a box of its
   own, 100 wide, stretched to the drawing's width; its edges keep a 1 px line */
function Projection({ a, b, y }: { a: number; b: number; y: number }) {
  const x = (n: number): string => (n * 100).toFixed(3);
  return (
    <svg x="0" y={y} width="100%" height={Z} viewBox={`0 0 100 ${Z}`} preserveAspectRatio="none" aria-hidden="true">
      <polygon className="prover-proj" points={`${x(a)},0 ${x(b)},0 100,${Z} 0,${Z}`} />
      <line className="prover-proj-e" x1={x(a)} y1="0" x2="0" y2={Z} vectorEffect="non-scaling-stroke" />
      <line className="prover-proj-e" x1={x(b)} y1="0" x2="100" y2={Z} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function Scale({ t, reply }: { t: OnceScale; reply: Reply }) {
  return (
    <>
      <p className="prover-cap">
        <span className="label">GPU time (to scale)</span>
      </p>
      <p className="prover-bar-n">
        <span className="label">
          <b>Once</b>
          {T(` ${t.once} `)}
          <span className="u">GPU-s</span>
        </span>
        <span className="label">
          {'then one tick per reply ('}
          <b>{t.per}</b> <span className="u">GPU-s</span>
          {' each)'}
        </span>
      </p>
      <Svg h={H + Z + R + OUT} label={`${t.label}. ${reply.label}`} cls="is-once">
        <rect
          className={t.ticks ? 'prover-strip' : 'prover-strip is-many'}
          x={pc(t.w0)}
          y="0.5"
          width={pc(1 - t.w0)}
          height={H - 1}
        />
        <g className="prover-ticks">
          {t.ticks?.map((n) => {
            const x = pc(t.w0 + n * t.wr);
            return <line key={n} className="prover-reply" x1={x} x2={x} y1="0" y2={H} />;
          })}
        </g>
        <rect className="prover-once" x="0.5" y="0.5" width={pc(t.w0)} height={H - 1} fill="url(#prover-h-once)" />
        <Projection a={t.w0} b={t.w0 + t.wr} y={H} />
        <rect className="prover-reply-1" x={pc(t.w0)} y="0" width={pc(t.wr)} height={H} />
        <text className="prover-zoom-t" x={pc(capMid(t.w0, t.w0 + t.wr))} y={H + Z - CAP_B} textAnchor="middle">
          Single reply breakdown
        </text>
        <Parts reply={reply} y={H + Z} />
      </Svg>
    </>
  );
}

function Reply1({ t, reply }: { t: OnceWords; reply: Reply }) {
  return (
    <>
      <p className="prover-cap">
        <span className="label">Single reply GPU time (to scale)</span>
        <span className="label">
          {'nil' in t.once ? (
            T(`one-time work: ${t.once.nil}`)
          ) : (
            <>
              {T(`one-time work: ${t.once.n} `)}
              <span className="u">GPU-s</span>
            </>
          )}
        </span>
      </p>
      <Svg h={R + 2 * OUT} label={reply.label} cls="is-parts">
        <Parts reply={reply} y={OUT} />
      </Svg>
    </>
  );
}

export function OnceDrawing({ c }: { c: Ctx }): ReactNode {
  const v = onceView(c);
  if (!v) return null;
  return v.top.kind === 'scale' ? <Scale t={v.top} reply={v.reply} /> : <Reply1 t={v.top} reply={v.reply} />;
}
