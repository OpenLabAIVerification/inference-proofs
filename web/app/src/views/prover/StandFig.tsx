/* Where a prover stands on a criterion (stand.ts): one drawing, and the one fact it cannot show. */
import { Cell } from '../../frame/pieces';
import { assertNever } from '../../lib/assert';
import { cx } from '../../lib/cx';
import { Svg, T } from './bits';
import { useLit } from './Sec';
import { pc } from './scale';
import type { Cells, Match, Stand as StandView, Trusted } from './stand';

/* what the criterion asks for, a cell each: filled when the prover has it, an outline when it does not */
function CellsFig({ d }: { d: Cells }) {
  return (
    <>
      <p className="prover-fg-cap">{T(d.caption)}</p>
      <ul className={cx('prover-fg-cells', d.cells.length > 4 && 'is-six')}>
        {d.cells.map((x) => (
          <li key={x.key} className={x.has ? 'is-has' : undefined}>
            <span>{T(x.label)}</span>
            <b className="d">{T(x.word)}</b>
          </li>
        ))}
      </ul>
      {d.visible ? (
        <p className="prover-fg-seen">
          <span className="prover-fg-dots" aria-hidden="true">
            {d.visible.list.map((x) => (
              <i key={x.key} className={x.fitted ? 'is-fit' : undefined} />
            ))}
          </span>
          {T(d.visible.words)}
        </p>
      ) : null}
    </>
  );
}

/* the prover's share of same tokens on the whole line, 0 to 100 %, each grade's zone as long as it is; under it the
   model's own copies, a line each so that two close ones never meet, then the zones' names, which the short ones could
   not hold */
function MatchFig({ d, name }: { d: Match; name: string }) {
  const lit = useLit();
  return (
    <div data-part="fidelity" className={lit('fidelity') ? 'is-lit' : undefined}>
      <p className="prover-fg-cap">How often it picks the original model’s next token</p>
      <Svg
        h={64 + 18 * d.copies.length}
        label={`${name}: ${d.me?.v ?? 'not measured'} %. ${d.copies.map((x) => `${x.label}: ${x.v} %`).join('. ')}`}
      >
        {d.me ? (
          <text className="prover-fg-me" x={pc(d.me.at)} y="16" textAnchor={d.me.at > 0.5 ? 'end' : 'start'}>
            {`${d.me.v} %`}
          </text>
        ) : null}
        {d.zones.map((z) => (
          <rect
            key={z.key}
            className={cx('prover-fg-zone', z.ink, z.here && 'is-here')}
            x={pc(z.from)}
            y="26"
            width={pc(z.to - z.from)}
            height="30"
          />
        ))}
        {d.copies.map((x, i) => (
          <g key={x.key}>
            <line className="prover-fg-copy" x1={pc(x.at)} x2={pc(x.at)} y1="58" y2={76 + 18 * i} />
            <text
              x={pc(x.at)}
              dx={x.at > 0.5 ? -7 : 7}
              y={76 + 18 * i}
              textAnchor={x.at > 0.5 ? 'end' : 'start'}
            >{`${x.label} ${x.v} %`}</text>
          </g>
        ))}
        {d.me ? <line className="prover-need" x1={pc(d.me.at)} x2={pc(d.me.at)} y1="21" y2="61" /> : null}
      </Svg>
      <ul className="prover-fg-zones">
        {d.zones.map((z) => (
          <li key={z.key} className={z.here ? 'is-here' : undefined}>
            <span className="mark">
              <Cell ink={z.ink} />
              <b>{z.label}</b>
            </span>
            <span>{z.range}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* who has to be trusted, from nobody to one party: the prover's place on that line */
function TrustedFig({ d }: { d: Trusted }) {
  return (
    <>
      <p className="prover-fg-cap">Who you have to trust, besides the math</p>
      <ol className="prover-fg-chain">
        {d.steps.map((x) => (
          <li key={x.key} className={x.here ? 'is-has' : 'is-off'} aria-current={x.here ? 'true' : undefined}>
            <b className="d">{T(x.label)}</b>
          </li>
        ))}
      </ol>
    </>
  );
}

export function Stand({ v, name }: { v: StandView; name: string }) {
  const d = v.drawing;
  const figure = () => {
    switch (d.kind) {
      case 'cells':
        return <CellsFig d={d} />;
      case 'match':
        return <MatchFig d={d} name={name} />;
      case 'trusted':
        return <TrustedFig d={d} />;
      default:
        return assertNever(d);
    }
  };
  return (
    <div className="prover-fg">
      {figure()}
      {v.note ? <p className="prover-fg-note">{T(v.note)}</p> : null}
    </div>
  );
}
