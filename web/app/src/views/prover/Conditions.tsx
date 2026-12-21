/* Cost, one fold down, the first list (records.ts conditions): how the figures were taken (the serving run, the proving
   sessions and their held seconds, the split, writing, the verifier, the files of a proof, where it ran), or for a prover the view holds no row for, what the card's record says of its runs; and with either,
   from which reply the one-time work is a set share of the total and the device use during prove (STANDARD.md §4.2
   #8, #12, §4.6); last, each figure a record made before STANDARD.md took by an earlier method (§11.4). */
import type { ReactNode } from 'react';
import { Html } from '../../frame/Html';
import { html, Kv, Out, Rec, T, Term } from './bits';
import { bareRan, deviceView, endedView, onceMark } from './costing';
import type { Ctx } from './ctx';
import { type Captured, captured, commitWords, conditions } from './records';

/* the lines of the fold that need no row of the view: the one-time work's share, the device use; then, from the row
   where it has them, the replies that ended at a declared end token (STANDARD.md §3.1, §4.8) */
function Lines({ c }: { c: Ctx }) {
  const m = onceMark(c);
  const dv = deviceView(c);
  const ended = endedView(c);
  return (
    <>
      {m ? (
        <div>
          <dt className="label">One-time work</dt>
          <dd>
            {T(m.share)}
            <b className="data">{m.marks}</b>
            {T(` replies on${m.record ? ' (' : ''}`)}
            {m.record ? (
              <>
                <Rec path={m.record} label="record of the reply after which one-time work is a set share" />
                {')'}
              </>
            ) : null}
          </dd>
        </div>
      ) : null}
      {dv.lines.map((x) => (
        <div key={x.name}>
          <dt className="label">{x.name}</dt>
          <dd>
            <b className="data">{x.n}</b> <span className="muted">{T(x.words)}</span>
          </dd>
        </div>
      ))}
      <Kv k="Prover CPU">{dv.cpu}</Kv>
      {ended.map((x) => (
        <div key={x.name}>
          <dt className="label">{x.name}</dt>
          <dd>
            <b className="data">{x.n}</b> <span className="muted">{T(x.words)}</span>
          </dd>
        </div>
      ))}
    </>
  );
}

/* §11.4: a figure a record made before STANDARD.md captured by an older method, one line per note */
export function Earlier({ list }: { list: readonly Captured[] }) {
  return (
    <>
      {list.map((x) => (
        <div key={x.key}>
          <dt className="label">Earlier method</dt>
          <dd>
            <span className="muted">{T(`${x.figures}: `)}</span>
            {T(x.words)}
          </dd>
        </div>
      ))}
    </>
  );
}

/* the figures of Cost (STANDARD.md §4.2 #1 to #14) */
const COST_FIGURES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14] as const;

function Commit({ c, x, name }: { c: Ctx; x: string | null; name: string }): ReactNode {
  if (!x) return null;
  return (
    <>
      {`, ${name} `}
      <Out href={`${c.view.repository}/commit/${x}`}>
        <code>{commitWords(x)}</code>
      </Out>
    </>
  );
}

export function Conditions({ c }: { c: Ctx }) {
  const v = conditions(c);
  const w = v.writing;
  return (
    <dl className="prover-said is-flat">
      <Kv k="Serving">
        {v.serving ? (
          <>
            {T(v.serving.words)}
            {v.serving.run ? (
              <>
                <Rec path={v.serving.run.path}>{v.serving.run.name}</Rec>
                {')'}
              </>
            ) : null}
          </>
        ) : null}
      </Kv>
      <Kv k="Proving">
        {v.proving ? (
          <>
            {T(v.proving.before)}
            <Term word="session">sessions</Term>
            {T(v.proving.after)}
          </>
        ) : null}
      </Kv>
      <Kv k="Split">{v.split ? T(v.split) : null}</Kv>
      <Kv k="Fixed work">{v.fixed ? T(v.fixed) : null}</Kv>
      <Kv k="Accepted">{v.accepted ? T(v.accepted) : null}</Kv>
      {w ? (
        <div>
          <dt className="label">Generation</dt>
          <dd>
            <Html as="span" html={html(w, c.s.id)} />
          </dd>
        </div>
      ) : null}
      <Lines c={c} />
      <Kv k="Verifying">
        {v.verifying ? (
          <>
            <code>{v.verifying.program}</code>
            {T(v.verifying.words)}
          </>
        ) : null}
      </Kv>
      <Kv k="Proof size">
        {v.size ? (
          <>
            {T(v.size.words)}
            <code>{v.size.files}</code>
          </>
        ) : null}
      </Kv>
      <Kv k="Ran on">
        {v.ran ? (
          <>
            {T(v.ran.providers)}
            {v.ran.image ? (
              <>
                {', image '}
                <code>{v.ran.image}</code>
              </>
            ) : null}
            <Commit c={c} x={v.ran.harness} name="harness" />
            <Commit c={c} x={v.ran.adapter} name="adapter" />
          </>
        ) : null}
      </Kv>
      <Earlier list={captured(c, COST_FIGURES)} />
    </dl>
  );
}

/* a prover the view holds no row for: what the card's record says of its runs */
export function Bare({ c }: { c: Ctx }) {
  return (
    <dl className="prover-said is-flat">
      <Lines c={c} />
      <Kv k="Ran on">{T(bareRan(c))}</Kv>
    </dl>
  );
}
