/* The deep dive of a prover (/p/<id>/deep-dive[/<part>]): everything its page rests on, for a reader who checks it, on
   the whole width and with nothing folded. The contents stay beside the parts and say which one is read. */
import { getRouteApi } from '@tanstack/react-router';
import { Fragment, type MouseEvent, type ReactNode, useMemo, useRef } from 'react';
import { deepDive, prover as proverAddr, slug } from '../../app/addr';
import { go } from '../../app/nav';
import { ink, useCardWorld } from '../../card';
import { A } from '../../frame/link';
import { Crumb, Grade, Lost } from '../../frame/pieces';
import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import { NoRecord, ReadAsLine, ReadFrom, Rec, T, ViewData, X } from './bits';
import { CheckRecords } from './Checks';
import { CostRecords } from './CostRecords';
import { readAsView } from './copies';
import { givenOnce, setupsOf } from './costing';
import { type Ctx, ctxOf } from './ctx';
import { type DeepParams, NO_PROVER, partsOf } from './def';
import { usePart } from './dom';
import { Fidelity } from './Fidelity';
import { critView } from './grading';
import { Sessions } from './Sessions';
import { Statement } from './Statement';

function Measured({ c }: { c: Ctx }) {
  const setups = setupsOf(c);
  const files = givenOnce(c);
  return (
    <>
      {setups.length || files ? (
        <dl className="prover-said is-flat">
          {setups.length ? (
            <div>
              <dt className="label">One-time setup</dt>
              <dd>
                {'includes a setup every session reuses: '}
                {setups.map((u, i) => (
                  <Fragment key={u.key}>
                    {i ? ', ' : null}
                    <Rec path={u.record}>{`${u.seconds} GPU-s`}</Rec>
                  </Fragment>
                ))}
              </dd>
            </div>
          ) : null}
          {files ? (
            <div>
              <dt className="label">Sent once</dt>
              <dd>{T(`files the verifier needs once, not counted in the proof size: ${files}`)}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      <CostRecords c={c} />
    </>
  );
}

/* the words behind a grade: the publisher's, our reading of them, and why the grade; for Fidelity, every copy too */
function Words({ c, at }: { c: Ctx; at: number }) {
  const { s } = c;
  const cr = s.criteria[at];
  if (!cr) return null;
  const v = critView(c, cr, at);
  const { x } = v;
  return (
    <>
      <Grade c={cr} />
      {cr.id === 'faithful_model' ? <Fidelity c={c} /> : null}
      {x?.extra ? <X h={x.extra} id={s.id} /> : null}
      {x?.why ? (
        <>
          <h3 className="d prover-h4">Why this grade</h3>
          <X h={x.why} id={s.id} />
        </>
      ) : null}
      {x?.evidence ? (
        <>
          <h3 className="d prover-h4">
            {T(x.evidence_label || 'Evidence')}
            {v.counts ? <span className="prover-sub">{T(v.counts)}</span> : null}
          </h3>
          <X h={x.evidence} id={s.id} />
        </>
      ) : null}
      {x ? <ReadFrom path={v.from} /> : <NoRecord what="quote or reading note" />}
    </>
  );
}

/* the publisher's own words on soundness, whole, with what they cover (STANDARD.md §4.2 #19) */
function Security({ c }: { c: Ctx }) {
  const { s, row, d } = c;
  const readAs = readAsView(row?.security?.read_as);
  const foot = d?.criteria?.foot;
  return (
    <>
      {foot ? <X h={foot.html} id={s.id} /> : <p>{T(s.security?.words ?? 'not stated')}</p>}
      {readAs ? (
        <p>
          {foot ? T(`Stated security: ${row?.security?.words ?? ''}`) : null}
          <ReadAsLine r={readAs} />
        </p>
      ) : null}
      <ReadFrom path={row?.security?.source} />
    </>
  );
}

function bodyOf(c: Ctx, part: string): ReactNode {
  switch (part) {
    case 'cost':
      return <Measured c={c} />;
    case 'statement':
      return <Statement c={c} />;
    case 'security':
      return <Security c={c} />;
    case 'checks':
      return <CheckRecords c={c} />;
    case 'sessions':
      return <Sessions c={c} />;
    default:
      return <Words c={c} at={c.s.criteria.findIndex((x) => slug(x.name) === part)} />;
  }
}

function Deep({ c, p }: { c: Ctx; p: DeepParams }) {
  const { s } = c;
  const w = useCardWorld();
  const sheet = useRef<HTMLDivElement>(null);
  const read = usePart(sheet, s.id, p.part) ?? p.part;
  const parts = partsOf(s);
  /* moving inside the page is no step of the history */
  const onPart = (e: MouseEvent, id: string): void => {
    if (e.metaKey || e.ctrlKey) return;
    e.preventDefault();
    e.stopPropagation();
    go(deepDive(s.id, id), { replace: true });
  };
  return (
    <ViewData value={c.view}>
      <div className={cx('page prover prover-deep', vars({ '--m': ink(w, s.rungRef) }))}>
        <Crumb to={proverAddr(s.id)}>{s.name}</Crumb>
        <h1 className="h1">
          <b>{s.name}</b> deep dive
        </h1>
        <div className="prover-deep-g">
          <nav className="prover-deep-n" aria-label="Contents">
            <ol>
              {parts.map((x) => (
                <li key={x.id}>
                  <A
                    className="d"
                    href={deepDive(s.id, x.id)}
                    aria-current={read === x.id ? true : undefined}
                    onClick={(e) => onPart(e, x.id)}
                  >
                    {x.name}
                  </A>
                </li>
              ))}
            </ol>
          </nav>
          <div className="prover-sheet" ref={sheet}>
            {parts.map((x) => (
              <section key={x.id} className="prover-deep-s" data-deep={x.id}>
                <h2 className="h2 prover-band">{x.name}</h2>
                {bodyOf(c, x.id)}
              </section>
            ))}
          </div>
        </div>
      </div>
    </ViewData>
  );
}

const route = getRouteApi('/p/$id/deep-dive/{-$part}');
const root = getRouteApi('__root__');

export function DeepView() {
  const { p, words } = route.useLoaderData();
  const { board, view } = root.useLoaderData();
  const s = board.system(p.id);
  const c = useMemo(() => (s ? ctxOf(board, view, words, s) : null), [board, view, words, s]);
  return c ? <Deep key={p.id} c={c} p={p} /> : <Lost title={NO_PROVER} address={`/p/${p.id}`} />;
}
