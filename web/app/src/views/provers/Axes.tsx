/* On two axes: one column a model, a prover a mark at its value with its small card; the measure going up and the one
   going across are chosen in the title (/axes/<x>/<y>); across "model size" the marks of a model stand on one line,
   across another measure each column is a panel with its own scale. Pointing at a mark on two measures draws a line to
   each axis and its two values.

   Layout: the plots' boxes are the CSS's (provers.css: their height from the window, one under the other when a column
   would be narrow), right in the first frame. What stands on a plot is placed from the plots' geometry and each name's
   size (./plots.ts, ./place.ts). The prerender places it for a window of 1440 by 900 px (./first.ts), which is what a
   reader sees with scripts off. A name's place depends on the names around it, so another window's placing differs;
   until the browser has placed it for its own, what stands on the plots is not shown (is-laid, provers.css). */
import { getRouteApi } from '@tanstack/react-router';
import { Fragment, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useKeys } from '../../app/keys';
import { useLayout } from '../../app/layout';
import { back, go } from '../../app/nav';
import { frame, useFrame } from '../../app/store';
import { ink, useCardWorld } from '../../card';
import { ProverCard } from '../../frame/ProverCard';
import { params } from '../../lib/format';
import { vars } from '../../lib/vars';
import { type AxesParams, axesCanon, axesMeta, MEASURE_NAME, type Measure, XS, type YMeasure, YS } from './def';
import { firstFrame, firstSizes } from './first';
import { planeInput, tagSizes } from './measure';
import { MEAS } from './measures';
import { dotsBefore, moveMarks, revealAxes, useBefore } from './moves';
import { type Option, OptionText, usePicker } from './Picker';
import { Plot } from './Plot';
import { Chev, inked, ModelBand, Top } from './parts';
import { type Sizes, sameSizes } from './place';
import { column, type Frame, frameOf, type Guide, nameOf, sameFrame, scales, stackedHeight } from './plots';

const route = getRouteApi('/axes/{-$x}/{-$y}');
const rootApi = getRouteApi('__root__');
const px = (n: number): string => `${n}px`;

/* the placing: for the geometry measured and the names' sizes, shown once both are the page's own; the change of
   measure whose marks have moved */
type Laying = { f: Frame; sizes: Sizes; laid: boolean; played: ReadonlyMap<string, DOMRect> | null };

export function Axes() {
  const { p } = route.useLoaderData();
  const { board: B } = rootApi.useLoaderData();
  const w = useCardWorld();
  const [from] = useState(() => frame().from);
  const sc = scales(B, p.x, p.y);
  const [lay, setLay] = useState<Laying>(() => {
    const f = firstFrame(B, p, sc);
    return {
      f,
      sizes: firstSizes(
        B.rungs.map((r, i) => column(B, r, i, f, sc)),
        !!sc.mX,
      ),
      laid: false,
      played: null,
    };
  });
  const { f } = lay;
  const cols = B.rungs.map((r, i) => column(B, r, i, f, sc));
  /* the guide of the mark pointed at, on two measures: the plot it stands on, on the axes it was drawn for */
  const [pointed, setGuide] = useState<{ at: AxesParams; rung: string; g: Guide } | null>(null);
  const guide = pointed?.at === p ? pointed : null;
  const root = useRef<HTMLDivElement>(null);
  const plane = useRef<HTMLDivElement>(null);
  const { mY, mX, sy } = sc;
  const facet = mX != null;
  /* the measure across, as the sentence of the h1 and the title says it */
  const xName = MEASURE_NAME[p.x].toLowerCase();
  /* another measure: where each mark was, read before it is drawn again */
  const moved = useBefore(p, () => dotsBefore(plane.current));

  /* measured: the plots' geometry, then each name; once they hold, shown, and what changed moves (once) */
  const settle = (): void => {
    const pl = plane.current;
    if (!pl) return;
    const nf = frameOf(B, p.x, p.y, planeInput(pl));
    const ns = sameFrame(nf, lay.f) ? tagSizes(pl) : lay.sizes;
    if (!sameFrame(nf, lay.f) || !sameSizes(ns, lay.sizes)) {
      setLay({ ...lay, f: nf, sizes: ns });
      return;
    }
    if (lay.laid && lay.played === moved) return;
    setLay({ ...lay, laid: true, played: moved });
    if (moved) moveMarks(pl, moved);
  };
  useLayoutEffect(settle);
  /* the window changed size, or the faces landed: laid again in the same frame, and nothing plays */
  useLayout(() => {
    setGuide(null);
    settle();
  });
  /* the axes last drawn: the switch of the three layouts leads back to them */
  useEffect(() => {
    useFrame.setState({ axes: axesCanon(p) });
  }, [p]);
  /* the first drawing: revealed */
  useLayoutEffect(() => {
    if (root.current) revealAxes(root.current, from);
  }, [from]);
  useKeys([
    [
      'Escape',
      () => {
        back();
        return undefined;
      },
    ],
  ]);

  /* ---------- the two measures, chosen in the title ---------- */
  const to = (x: Measure, y: YMeasure): void => go(axesCanon({ x: x === y ? 'size' : x, y }), { replace: false });
  const pickY = usePicker({
    options: () =>
      YS.map(
        (k): Option => ({
          kind: 'item',
          id: k,
          on: k === p.y,
          node: <OptionText label={MEAS[k].name} sub={MEAS[k].cap} />,
        }),
      ),
    onPick: (k) => {
      const y = YS.find((x) => x === k);
      if (y) to(p.x === y ? 'size' : p.x, y);
    },
    cards: false,
    up: () => false,
    label: 'Y-axis metric',
  });
  const pickX = usePicker({
    options: () =>
      XS.filter((k) => k !== p.y).map(
        (k): Option => ({
          kind: 'item',
          id: k,
          on: k === p.x,
          node: (
            <OptionText label={nameOf(k)} sub={k === 'size' ? 'One column per model, largest first' : MEAS[k].cap} />
          ),
        }),
      ),
    onPick: (k) => {
      const x = XS.find((m) => m === k);
      if (x) to(x, p.y);
    },
    cards: false,
    up: () => false,
    label: 'X-axis metric',
  });

  const planeCls = vars({
    '--n': B.rungs.length,
    '--provers-hstack': px(stackedHeight(B, p.x, p.y)),
    '--g': px(f.G),
  });
  return (
    <div className="page provers provers-axes" ref={root}>
      <Top
        at={{ k: 'axes', address: axesCanon(p) }}
        from={from}
        title={(h1) => (
          <h1 {...h1} className="h1 provers-h1" aria-label={axesMeta(p).title}>
            <span className="provers-pick">
              <button type="button" className="provers-pb" data-pick="y" {...pickY.button}>
                {mY.name}
                <Chev />
              </button>
              {pickY.list}
            </span>{' '}
            {/* "by" never hangs at the end of a line: it stays with the measure it introduces */}
            <span className="provers-nw">
              <span className="provers-by">by</span>{' '}
              <span className="provers-pick">
                <button type="button" className="provers-pb" data-pick="x" {...pickX.button}>
                  {xName}
                  <Chev />
                </button>
                {pickX.list}
              </span>
            </span>
          </h1>
        )}
      />
      <Caption p={p} />
      <div className={`provers-plane${facet ? ' is-facet' : ''}${lay.laid ? ' is-laid' : ''} ${planeCls}`} ref={plane}>
        {cols.map((c, i) => (
          <Fragment key={c.r.id}>
            <header className={`provers-ch ${vars({ '--i': i })} ${inked(ink(w, c.r))}`}>
              <ModelBand id={c.r.id} model={c.r.model} keyed />
              <span className="label">{`${params(c.r.parameters_total)} parameters`}</span>
            </header>
            <Plot
              c={c}
              i={i}
              f={f}
              sizes={lay.sizes}
              ticks={sy.ticks}
              facet={facet}
              guide={guide && guide.rung === c.r.id ? guide.g : null}
              setGuide={(g) => setGuide(g ? { at: p, rung: c.r.id, g } : null)}
            />
            <footer className={`provers-off ${vars({ '--i': i })}`}>
              {c.out.map((o) => (
                <div key={o.k} className="provers-offr">
                  <span className="label">{`${o.k} not measured`}</span>
                  <span className="provers-offc">
                    {o.list.map((s) => (
                      <ProverCard key={s.id} system={s} size="plate" />
                    ))}
                  </span>
                </div>
              ))}
            </footer>
          </Fragment>
        ))}
      </div>
    </div>
  );
}

/* the caption: scale note, the site's sentence on models, and what a full and a hollow mark say */
function Caption({ p }: { p: AxesParams }) {
  const mY = MEAS[p.y];
  const mX = p.x === 'size' ? null : MEAS[p.x];
  const yNote = mY.lin ? 'Linear scale · higher is better' : 'Log scale · lower is better';
  return (
    <div className="provers-cap">
      <span className="provers-capl">
        <span className="label">
          <i className="provers-arr is-up" aria-hidden="true" />
          {yNote}
        </span>
        {mX ? (
          <span className="label">
            <i className="provers-arr" aria-hidden="true" />
            {mX.lin ? 'Linear scale' : 'Log scale'}
          </span>
        ) : null}
      </span>{' '}
      <span className="provers-key label">
        <span>
          <i className="provers-sq is-passed" aria-hidden="true" />
          Passed
        </span>
        <span>
          <i className="provers-sq" aria-hidden="true" />
          Not passed yet
        </span>
      </span>
    </div>
  );
}
