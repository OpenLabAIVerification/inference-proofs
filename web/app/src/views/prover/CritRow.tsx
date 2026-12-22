/* One criterion: its question and its grade on four columns, then where the prover stands on it on eight (stand.ts: a
   drawing). Open, it shows what each grade still needs (grading.ts critView) and who acts; the publisher's words and the
   reason of the grade are the deep dive's. An opening the reader asked for arrives; one the page made (an address, Back) is still. */
import { useLayoutEffect, useRef } from 'react';
import { deepDive } from '../../app/addr';
import { reveal } from '../../app/motion';
import { ask } from '../../card';
import { Html } from '../../frame/Html';
import { A } from '../../frame/link';
import { Grade, gradeInk } from '../../frame/pieces';
import { cx } from '../../lib/cx';
import { html, T } from './bits';
import type { Ctx } from './ctx';
import type { CritView, Step } from './grading';
import { useLit } from './Sec';
import { Stand } from './StandFig';
import { standOf } from './stand';

function StepList({ st, id }: { st: Step; id: string }) {
  return (
    <div className={cx('prover-step', st.reached && 'is-has')}>
      <p className="label">{st.label}</p>
      <span className="prover-tk-b" />
      {st.reached ? <p className="prover-sub">reached</p> : null}
      {st.items.length ? (
        <ol>
          {st.items.map((it) => (
            <li key={it.n}>
              <b>{it.n}</b>
              {it.text ? (
                <Html as="span" html={html(it.text, id)} />
              ) : (
                <span>
                  <span className="muted">not recorded</span>
                </span>
              )}
              {it.by ? <em className="tag">{T(it.by)}</em> : null}
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}

function Body({ c, v }: { c: Ctx; v: CritView }) {
  const { s } = c;
  if (!v.g) return null;
  return (
    <>
      {v.kv.length ? (
        <dl className="prover-kv">
          {v.kv.map((q) => (
            <div key={q.key}>
              <dt className="label">{T(q.k)}</dt>
              <Html as="dd" html={html(q.v, s.id)} />
            </div>
          ))}
        </dl>
      ) : null}
      <div className={cx('prover-steps', gradeInk(v.c))}>
        {v.steps.map((st) => (
          <StepList key={st.key} st={st} id={s.id} />
        ))}
      </div>
      {v.oneWho ? (
        <p className="prover-who">
          <span className="label">Who acts</span>
          {T(` ${v.oneWho}`)}
        </p>
      ) : null}
    </>
  );
}

export function CritRow({
  c,
  v,
  open,
  arrive,
  onToggle,
}: {
  c: Ctx;
  v: CritView;
  open: boolean;
  /* the opening plays (the reader's, not the page's) */
  arrive: boolean;
  onToggle: (slug: string, open: boolean) => void;
}) {
  const { s } = c;
  const { c: cr, g, slug } = v;
  const lit = useLit();
  const body = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (open && arrive) reveal(body.current?.children, { stagger: 30, y: 8 });
  }, [open, arrive]);
  const stand = standOf(c, g);
  return (
    <div
      className={cx('prover-cr', open && 'is-open', lit(`criterion:${cr.id}`) && 'is-lit')}
      data-part={`criterion:${cr.id}`}
      data-crit={slug}
    >
      <div className="prover-cr-q">
        <p className="label">{cr.name}</p>
        <h3 className="h3">{T(ask(cr))}</h3>
        <Grade c={cr} mod="is-l" />
        {g?.reading ? <span className="prover-sub">our reading</span> : null}
      </div>
      <div className={cx('prover-cr-m', gradeInk(cr))}>
        {stand ? <Stand v={stand} name={s.name} /> : null}
        {!stand && v.sentence ? <Html as="p" className="prover-cr-s" html={html(v.sentence, s.id)} /> : null}
        {g ? (
          <p className="prover-cr-a">
            <button
              className="prover-cr-t"
              type="button"
              aria-expanded={open}
              aria-controls={`prover-crb-${slug}`}
              aria-label={`What each grade needs: ${cr.name}`}
              onClick={() => onToggle(slug, !open)}
            >
              <i />
              <span>What each grade needs</span>
            </button>
            <A className="lnk" href={deepDive(s.id, slug)} aria-label={`Quotes and reasons: ${cr.name}`}>
              Quotes and reasons
            </A>
          </p>
        ) : null}
      </div>
      {g ? (
        <div className="prover-crb" id={`prover-crb-${slug}`} hidden={!open} ref={body}>
          <Body c={c} v={v} />
        </div>
      ) : null}
    </div>
  );
}
