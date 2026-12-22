/* The way down from a prover's page: its deep dive, and each of the deep dive's parts. */
import { deepDive } from '../../app/addr';
import { A } from '../../frame/link';
import type { Ctx } from './ctx';
import { partsOf } from './def';

export function DeepLinks({ c }: { c: Ctx }) {
  const { s } = c;
  return (
    <section className="prover-dd">
      <h2 className="h2">
        <A href={deepDive(s.id)}>Deep dive</A>
      </h2>
      <p className="prover-line">The quotes, ranges, trials and logs behind this page.</p>
      <ul>
        {partsOf(s).map((x) => (
          <li key={x.id}>
            <A className="lnk" href={deepDive(s.id, x.id)}>
              {x.name}
            </A>
          </li>
        ))}
      </ul>
    </section>
  );
}
