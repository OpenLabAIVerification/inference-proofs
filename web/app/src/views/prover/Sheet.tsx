/* The data sheet of a prover's page: the head, the rail, the three sections, the way to the
   deep dive, the foot. The page draws it again only when
   what it shows changes (the element is kept, Page.tsx): a mark on the card, a part lit, the section read reach the
   pieces that show them through their contexts (Sec, Rail). Drawn afresh for another prover (keyed by the page). */
import type { Ref } from 'react';
import { Cost } from './Cost';
import { Criteria } from './Criteria';
import type { Ctx } from './ctx';
import { DeepLinks } from './DeepLinks';
import { Head } from './Head';
import { Others } from './Others';
import { Rail } from './Rail';
import { Runs } from './Ran';
import type { Crit } from './state';

/* the hatch of the page's drawings: writing the reply */
const DEFS = (
  <svg className="prover-defs" width="0" height="0" aria-hidden="true">
    <defs>
      <pattern id="prover-h-gen" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect className="prover-h-gen" width="1" height="7" />
      </pattern>
    </defs>
  </svg>
);

export function Sheet({
  c,
  crit,
  onCrit,
  openOther,
  head,
  rail,
}: {
  c: Ctx;
  crit: Crit;
  onCrit: (slug: string, open: boolean) => void;
  openOther: (id: string, el: HTMLElement) => void;
  head: Ref<HTMLElement>;
  rail: Ref<HTMLDivElement>;
}) {
  return (
    <>
      {DEFS}
      <Head c={c} ref={head} />
      <Rail id={c.s.id} name={c.s.name} ref={rail} />
      <Cost c={c} />
      <Criteria c={c} crit={crit} onCrit={onCrit} />
      <Runs c={c} />
      <DeepLinks c={c} />
      <Others c={c} open={openOther} />
    </>
  );
}
