/* The drawing of one request: each part lit or unlit for the step, the brackets under what a figure measures, the
   times under their parts, what a check alters and what the verifier answers (drawModel.ts). Where each stands, and how
   large, is the style sheet's (learn.css, the drawing's arithmetic): the markup holds what the drawing shows and the
   values the style sheet cannot know (draw.ts), never a size, so the page drawn on the server is the page at every
   size and hydration moves nothing.

   The elements stay from step to step, so a part that lights or a bracket that moves does so through the style
   sheet's transitions; an entrance plays through the classes `play` gives. A bracket the step does not use keeps its
   last place and fades there. */
import { type ReactNode, type Ref, useId, useMemo, useState } from 'react';
import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import { DrawFx } from './DrawFx';
import { Arrow, Dashes, Sheet, Ticks, VMark } from './DrawParts';
import { DrawText } from './DrawText';
import { type Drawn, modelName, type Place } from './draw';
import { drawView, tokens } from './drawModel';
import type { Ctx, It, Span, Step } from './kinds';

/* the entrance of a step: the lines of a text arrive in reading order (their delay and spread), the parts born on this
   step drop in, the verifier reads once */
export type Play = { prompt?: [string, string]; reply?: [string, string]; born: readonly It[]; scan: boolean };

type Props = {
  c: Ctx;
  /* the step, or null on the hub (every part lit, no figure under it) */
  st: Step | null;
  places: readonly Place[];
  ptag: string;
  still: boolean;
  play: Play | null;
  hidden: boolean;
  /* the values of the drawing of this request (draw.ts drawing) */
  D: Drawn;
  NP: number;
  NR: number;
  ref?: Ref<HTMLDivElement>;
};

type Brk = readonly [Span | null, Span | null];
const BRACKETS: readonly ['b1', 'b2'] = ['b1', 'b2'];
const sameSpan = (a: Span | null, b: Span | null): boolean => a === b || (!!a && !!b && a[0] === b[0] && a[1] === b[1]);

export function Drawing({ c, st, places, ptag, still, play, hidden, D, NP, NR, ref }: Props) {
  const uid = `lh${useId().replace(/[^a-z0-9]/gi, '')}`;
  const M = c.model;
  const nameCls = useMemo(() => modelName(M), [M]);
  const v = drawView(st, c, places, ptag);
  /* the brackets keep where they were when they go off */
  const [kept, setKept] = useState<Brk>(v.brk);
  const at: Brk = [v.brk[0] ?? kept[0], v.brk[1] ?? kept[1]];
  if (!sameSpan(at[0], kept[0]) || !sameSpan(at[1], kept[1])) setKept(at);
  const on = (id: It): boolean => v.lit.includes(id);
  const dim = (id: It): string | false => !on(id) && 'is-dim';
  const born = (id: It): string | false => !!play?.born.includes(id) && 'is-born';
  const playing = (id: It): string | false => {
    const t = id === 'prompt' || id === 'reply' ? play?.[id] : undefined;
    return !!t && cx('is-play', vars({ '--pb': t[0], '--pd': t[1] }));
  };
  const itCls = (id: It): string =>
    cx('learn-it', dim(id), playing(id), born(id), id === 'verifier' && play?.scan && 'is-scan');
  const lab = (id: It, sub: string, children: ReactNode) => (
    <div className={cx('learn-lab', dim(id), v.off && 'is-off')} data-it={id}>
      {children}
      {sub ? <small>{sub}</small> : null}
    </div>
  );
  return (
    <div
      ref={ref}
      className={cx('learn-draw', D.cls, nameCls, vars(v.vars), v.fid && 'is-fid', still && 'is-still')}
      data-lit={v.lit.join(' ')}
      data-subs={v.subs ? '' : undefined}
      data-labels={v.off ? 'off' : undefined}
      data-brk={st?.brk.length ? '' : undefined}
      data-np={places.length || undefined}
      data-p1={places[0]?.at}
      data-p2={places[1]?.at}
      data-fx={v.fxs.length ? v.fxs.join(' ') : undefined}
      hidden={hidden}
    >
      <svg aria-hidden="true" shapeRendering="crispEdges">
        <defs>
          <pattern id={uid} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="1" height="6" fill="#fff" />
          </pattern>
        </defs>
        <g className={itCls('once')} data-it="once">
          <g className="learn-on">
            <rect className="learn-ob" fill={`url(#${uid})`} stroke="#fff" strokeDasharray="4 4" />
          </g>
          <g className="learn-off">
            <rect className="learn-ol learn-ob" strokeDasharray="4 4" />
          </g>
        </g>
        <g className={itCls('prompt')} data-it="prompt">
          <g className="learn-off">
            <Sheet />
          </g>
        </g>
        <Arrow a="prompt" b="model" dim={!(on('prompt') && on('model'))} />
        <g className={itCls('model')} data-it="model">
          <g className="learn-on">
            <rect className="learn-mbox learn-mb" />
            <Ticks k="m" cls="learn-tw" />
          </g>
          <g className="learn-off">
            <rect className="learn-ol learn-mo" />
          </g>
        </g>
        <Arrow a="model" b="reply" dim={!(on('model') && on('reply'))} />
        <g className={itCls('reply')} data-it="reply">
          <g className="learn-off">
            <Sheet />
          </g>
        </g>
        <Arrow a="reply" b="proof" dim={!(on('reply') && on('proof'))} />
        <g className={itCls('proof')} data-it="proof">
          <g className="learn-on">
            <rect className="learn-mbox learn-fb" />
            <Dashes />
          </g>
          <g className="learn-off">
            <rect className="learn-ol learn-fo" />
          </g>
        </g>
        <Arrow a="proof" b="verifier" dim={!(on('proof') && on('verifier'))} />
        <g className={itCls('verifier')} data-it="verifier">
          <g className="learn-on">
            <Ticks k="v" cls="learn-tw" />
            <VMark lit />
          </g>
          <g className="learn-off">
            <Ticks k="v" cls="learn-ol" />
            <VMark lit={false} />
          </g>
        </g>
      </svg>
      {D.texts.map((t) => (
        <DrawText key={t.id} id={t.id} cls={itCls(t.id)} toks={tokens(t, c, v.fx, NP, NR)} />
      ))}
      <div className={cx('learn-mname', dim('model'), born('model'))} data-it="model">
        <b>{M}</b>
      </div>
      {lab(
        'once',
        '',
        <span>
          One-time
          <br />
          work
        </span>,
      )}
      {lab('prompt', `${NP} tokens`, <span>Prompt</span>)}
      {lab(
        'model',
        '',
        on('model') ? (
          <span>Model</span>
        ) : (
          <>
            <span className="learn-labm">Model</span>
            <span className="learn-labn">{M}</span>
          </>
        ),
      )}
      {lab('reply', `${NR} tokens`, <span>Reply</span>)}
      {lab('proof', '', <span>Proof</span>)}
      {lab('verifier', '', <span>Verifier</span>)}
      {BRACKETS.map((id, n) => (
        <div key={id} className={cx('learn-brk', !v.brk[n] && 'is-off')} data-a={at[n]?.[0]} data-b={at[n]?.[1]}>
          <i className="l" />
          <i className="a" />
          <i className="b" />
        </div>
      ))}
      <DrawFx places={places} ptag={ptag} fx={v.fx} />
    </div>
  );
}
