/* One criterion (grading.ts critView): the question on three columns, the grade on two, the sentence and its track on
   five, the control on two. Open, it shows what each step still needs, the record's words, and two folds: its
   evidence and why this grade. An opening the reader asked for arrives; one the page made (an address, Back) is still. */
import { useLayoutEffect, useRef } from 'react';
import { href } from '../../app/addr';
import { reveal } from '../../app/motion';
import { ask } from '../../card';
import { Html } from '../../frame/Html';
import { A } from '../../frame/link';
import { Grade, gradeInk } from '../../frame/pieces';
import { cx } from '../../lib/cx';
import { AgreementBars } from './AgreementBars';
import { html, ReadFrom, T, X } from './bits';
import type { Ctx } from './ctx';
import { Fold } from './Fold';
import type { CritView, Step } from './grading';
import { useLit } from './Sec';

function Track({ v }: { v: CritView }) {
  return (
    <div className={cx('prover-track', gradeInk(v.c))} role="img" aria-label={v.track}>
      {v.steps.map((st) => (
        <span key={st.key} className={cx('prover-tk', st.reached && 'is-has')}>
          <span className="label">{st.label}</span>
          <span className="prover-tk-b">
            {st.items.map((it) => (
              <i key={it.n} />
            ))}
          </span>
        </span>
      ))}
    </div>
  );
}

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
  const { x, g } = v;
  if (!g) return null;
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
      {x?.extra ? <X h={x.extra} id={s.id} /> : null}
      {v.c.id === 'faithful_model' ? <AgreementBars c={c} g={g} /> : null}
      {x?.evidence ? (
        <Fold
          at={`criteria/${v.slug}-evidence`}
          summary={
            <>
              {T(x.evidence_label || 'Evidence')}
              {v.counts ? <span className="prover-sub">{T(v.counts)}</span> : null}
            </>
          }
        >
          <X h={x.evidence} id={s.id} />
          <ReadFrom path={v.from} />
        </Fold>
      ) : null}
      {x?.why ? (
        <Fold at={`criteria/${v.slug}-why`} summary="Why this grade">
          <X h={x.why} id={s.id} />
          <ReadFrom path={v.from} />
        </Fold>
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
  const { c: cr, g, x, slug } = v;
  const lit = useLit();
  const body = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (open && arrive) reveal(body.current?.children, { stagger: 30, y: 8 });
  }, [open, arrive]);
  const counts = T(v.counts);
  return (
    <div
      className={cx('prover-cr', open && 'is-open', lit(`criterion:${cr.id}`) && 'is-lit')}
      data-part={`criterion:${cr.id}`}
      data-crit={slug}
    >
      <div className="prover-cr-q">
        <p className="label">{cr.name}</p>
        <h3 className="h3">{T(ask(cr))}</h3>
      </div>
      <div className="prover-cr-g">
        <Grade c={cr} mod="is-l" />
        {g?.reading ? <span className="prover-sub">our reading</span> : null}
      </div>
      <div className="prover-cr-m">
        {v.sentence ? <Html as="p" className="prover-cr-s" html={html(v.sentence, s.id)} /> : null}
        {g ? <Track v={v} /> : null}
      </div>
      {v.counts ? (
        <p className="prover-sub prover-counts" hidden={open}>
          {x?.evidence ? (
            <A className="lnk" href={href(['p', s.id, 'criteria', `${slug}-evidence`])}>
              {counts}
            </A>
          ) : (
            counts
          )}
        </p>
      ) : null}
      {g ? (
        <button
          className="prover-cr-t"
          type="button"
          aria-expanded={open}
          aria-controls={`prover-crb-${slug}`}
          onClick={() => onToggle(slug, !open)}
        >
          <span>{v.missing ? `${v.missing} missing for Met` : 'Details'}</span>
          <i />
        </button>
      ) : null}
      {g ? (
        <div className="prover-crb" id={`prover-crb-${slug}`} hidden={!open} ref={body}>
          <Body c={c} v={v} />
        </div>
      ) : null}
    </div>
  );
}
