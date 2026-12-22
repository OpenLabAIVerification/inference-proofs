/* Criteria: the grades in their one order, then one row a criterion (CritRow). */
import { term as termAddr } from '../../app/addr';
import { A } from '../../frame/link';
import { Cell } from '../../frame/pieces';
import { NoRecord } from './bits';
import { CritRow } from './CritRow';
import type { Ctx } from './ctx';
import { critView, OFF_SCALE, SCALE } from './grading';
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

/* crit: the criterion open, and whether its opening plays */
export function Criteria({ c, crit, onCrit }: { c: Ctx; crit: Crit; onCrit: (slug: string, open: boolean) => void }) {
  const { s, row } = c;
  return (
    <Sec k="criteria" part="criteria">
      <SecHead id={s.id} k="criteria" name="How far can you trust it?" meta={<Scale />} />
      <div className="prover-crs">
        {s.criteria.map((cr, ci) => {
          const v = critView(c, cr, ci);
          const open = crit != null && crit.slug === v.slug;
          return <CritRow key={cr.id} c={c} v={v} open={open} arrive={open && !!crit?.play} onToggle={onCrit} />;
        })}
      </div>
      {row ? null : <NoRecord what="quotes, reading notes or missing items" />}
    </Sec>
  );
}
