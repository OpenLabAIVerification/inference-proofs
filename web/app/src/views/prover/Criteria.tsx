/* Criteria: the grades in their one order, then one row a criterion (CritRow), then the replies accepted and, one fold
   down, the stated security and which code it covers. */
import { term as termAddr } from '../../app/addr';
import { A } from '../../frame/link';
import { Cell } from '../../frame/pieces';
import { NoRecord, ReadAsLine, ReadFrom, T, Term, X } from './bits';
import { CritRow } from './CritRow';
import { readAsView } from './copies';
import type { Ctx } from './ctx';
import { Fold } from './Fold';
import { completeness, critView, OFF_SCALE, SCALE } from './grading';
import { Sec } from './Sec';
import { SecHead } from './SecHead';
import type { Crit } from './state';

function GradeMark({ g }: { g: readonly [string, string] }) {
  return (
    <A className="mark" href={termAddr(g[0])}>
      <Cell ink={g[1]} />
      <b>{g[0]}</b>
    </A>
  );
}
function Scale() {
  return (
    <div className="prover-scale">
      <span className="prover-scale-g">
        <span className="label">Grades</span>
        {SCALE.map((g) => (
          <GradeMark key={g[0]} g={g} />
        ))}
      </span>
      <span className="prover-scale-g">
        {OFF_SCALE.map((g) => (
          <GradeMark key={g[0]} g={g} />
        ))}
      </span>
    </div>
  );
}

function Foot({ c }: { c: Ctx }) {
  const { s, row, d } = c;
  const words = completeness(c);
  if (!row || words == null) return null;
  /* the security level's scope, where it rests on our reading of the publisher's words (AGENTS.md rule 9) */
  const readAs = readAsView(row.security?.read_as);
  return (
    <div className="prover-cr-foot">
      <p className="prover-foot-line">
        <Term word="completeness">Completeness</Term>
        {T(words)}
        Run check
      </p>
      {d?.criteria?.foot || readAs ? (
        <Fold at="criteria/scope" summary="Stated security and scope">
          {d?.criteria?.foot ? <X h={d.criteria.foot.html} id={s.id} /> : null}
          {readAs ? (
            <p>
              {T(`Stated security: ${row.security?.words ?? ''}`)}
              <ReadAsLine r={readAs} />
            </p>
          ) : null}
          <ReadFrom path={row.security?.source} />
        </Fold>
      ) : null}
    </div>
  );
}

/* crit: the criterion open, and whether its opening plays */
export function Criteria({ c, crit, onCrit }: { c: Ctx; crit: Crit; onCrit: (slug: string, open: boolean) => void }) {
  const { s, row } = c;
  return (
    <Sec k="criteria" part="criteria">
      <SecHead id={s.id} k="criteria" name="Criteria" meta={<Scale />} />
      <div className="prover-crs">
        {s.criteria.map((cr, ci) => {
          const v = critView(c, cr, ci);
          const open = crit != null && crit.slug === v.slug;
          return <CritRow key={cr.id} c={c} v={v} open={open} arrive={open && !!crit?.play} onToggle={onCrit} />;
        })}
      </div>
      <Foot c={c} />
      {row ? null : <NoRecord what="quotes, reading notes or missing items" />}
    </Sec>
  );
}
