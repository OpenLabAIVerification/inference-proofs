/* The call of a step: its lines (lines.ts Line), each drawn by its kind. The line marked data-fly holds what flies to
   the card when the step prints its part (press.ts). */
import { Fragment } from 'react';
import { A } from '../../frame/link';
import { Cell, Mark } from '../../frame/pieces';
import { assertNever } from '../../lib/assert';
import { Figure } from './Figure';
import { type Line, SCALE, type Shown, type Track } from './lines';
import { Rich } from './Rich';

/* a figure, or "not measured" in its place: bold, or in italics beside another model's name */
function Measured({ v, none }: { v: Shown; none: 'b' | 'i' }) {
  if (v != null) return <Figure text={v} />;
  return none === 'b' ? <b>not measured</b> : <i>not measured</i>;
}

const Reading = () => <>our reading</>;

function TrackLine({ t }: { t: Track }) {
  const mine = (
    <>
      <b className="learn-grade" data-fly="">
        <i className={`learn-cell ${t.ink}`} />
        {t.grade}
      </b>
      {t.reading ? <Reading /> : null}
    </>
  );
  return (
    <p className="learn-track">
      {t.at < 0 ? (
        <>
          {mine}
          <i className="learn-gap" />
        </>
      ) : null}
      {SCALE.map((g, i) => (
        <Fragment key={g}>
          {i > 0 ? <i className="learn-ln" /> : null}
          {t.at === i ? mine : <span className={i === 3 ? 'is-end' : undefined}>{g}</span>}
        </Fragment>
      ))}
    </p>
  );
}

function LineOf({ l }: { l: Line }) {
  switch (l.k) {
    case 'pre':
      return <p className="learn-pre">{l.text}</p>;
    case 'post':
      return <p className="learn-pre is-post">{l.text}</p>;
    case 'hero':
      return (
        <p className="learn-hero" data-fly="">
          <Figure text={l.fig} />
        </p>
      );
    case 'nil':
      return (
        <p className="learn-hero is-nil">
          <Figure text={null} />
        </p>
      );
    case 'word':
      return (
        <p className="learn-hero is-word" data-fly="">
          <span className="fig">
            <b>{l.text}</b>
          </span>
        </p>
      );
    case 'say':
      return (
        <p className="learn-say">
          <Rich r={l.r} />
        </p>
      );
    case 'sub':
      return (
        <p className="learn-sub">
          <Rich r={l.r} />
        </p>
      );
    case 'state':
      return (
        <p className="learn-state" data-fly="">
          <Cell ink={l.ink} />
          <span>{l.text}</span>
        </p>
      );
    case 'five':
      return (
        <ol className="learn-five">
          {l.rows.map((r) => (
            <li key={r.id}>
              <A data-step="" href={r.to}>
                {r.name}
              </A>
              <Mark word={r.grade} ink={r.ink} />
              {r.reading ? <Reading /> : null}
            </li>
          ))}
        </ol>
      );
    case 'track':
      return <TrackLine t={l.track} />;
    case 'sum':
      return (
        <p className="learn-sum">
          <Figure text={l.total} />
          <span>to generate and prove</span>
          <em>÷</em>
          <Figure text={l.serve} />
          <span>to serve</span>
        </p>
      );
    case 'pair':
      return (
        <p className="learn-pair">
          <span>
            <Figure text={l.q8} />
            <i>8-bit copy</i>
          </span>
          <span>
            <Figure text={l.q4} />
            <i>4-bit copy</i>
          </span>
        </p>
      );
    case 'others':
      return (
        <p className="learn-others">
          {l.models.map((m) => (
            <span key={m.id}>
              <b>{m.name}</b>
              <Measured v={m.serve} none="i" />
            </span>
          ))}
        </p>
      );
    default:
      return assertNever(l);
  }
}

/* a line's key: its kind (a call holds one line of a kind); the hero's figure too, so a figure that rolls (press.ts) is
   a node React drew for that figure alone */
const keyOf = (l: Line): string => (l.k === 'hero' ? `hero ${l.fig}` : l.k);

export function Call({ lines }: { lines: readonly Line[] }) {
  return lines.map((l) => <LineOf key={keyOf(l)} l={l} />);
}
