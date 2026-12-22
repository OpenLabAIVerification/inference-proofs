/* The front of a prover's card: its name, who publishes it and its standing, the model it ran, the cost of proving one
   reply against serving it (STANDARD.md §4.2 #5), three figures, the five criteria with their grades, the imprint.
   Shown, not told (web/DEPTH.md): a passed card prints no chip, its filled field says it. The model names the cost band.
   The layout is the same whatever the card holds: the publisher's line ends with what is missing, on a card not passed
   or one that lacks a required figure, or with nothing; the imprint ends with the version that
   replaced this one, or with nothing. No card prints a place: a model's cards run from first to
   last (web/DEPTH.md). */

import { criterion, type Sys } from '../model';
import type { Lacks, ProverFrontView, Publisher } from '../model/prover';
import { proverFront } from '../model/prover';
import type { Standing } from '../model/standing';
import { Field } from './Field';
import { Figs } from './Figs';
import { Foot } from './Foot';
import { Name } from './Name';
import { Part, type Print } from './Part';

/* a passed prover that lacks a required figure: the figure, where a place would stand */
function Lacking({ p, lacks }: { p: Print; lacks: Lacks }) {
  return (
    <Part p={p} name="position" className="ipc-lacks ipc-d" k="lacks">
      <span className="ipc-full">{lacks.long}</span>
      <span className="ipc-brief">{lacks.short}</span>
    </Part>
  );
}

/* an organisation's mark in the card's ink (its name when it has none), or a person's GitHub account */
function Pub({ pub }: { pub: Publisher }) {
  if (pub.kind === 'person')
    return (
      <span className="ipc-pub is-gh">
        <img className="ipc-pub-gh" src="/publishers/github.svg" alt="GitHub" loading="lazy" />
        <span className="ipc-pub-h">{pub.handle}</span>
      </span>
    );
  return (
    <span className="ipc-pub">
      {pub.mark ? (
        <img className="ipc-pub-m" src={`/${pub.mark}`} alt={pub.name} loading="lazy" />
      ) : (
        <span className="ipc-pub-n ipc-d">{pub.name}</span>
      )}
    </span>
  );
}

/* a prover not passed: what is missing, in the fullest form each width holds */
function Missing({ st }: { st: Standing }) {
  return (
    <span className="ipc-chip is-hollow">
      <span className="ipc-det is-long">{st.long}</span>
      <span className="ipc-det is-mid">{st.mid}</span>
      <span className="ipc-det is-short">{st.short}</span>
    </span>
  );
}

function Criteria({ p, list }: { p: Print; list: ProverFrontView['criteria'] }) {
  return (
    <Part p={p} name="criteria" className="ipc-crit is-bare" k="crit">
      {list.map((c) => (
        <Part key={c.id} p={p} name={criterion(c)} className="ipc-cr">
          <span className="ipc-cn ipc-d">{c.name}</span>
          <span className="ipc-gr ipc-d">{c.grade}</span>
          <i className={`ipc-cell ${c.ink}`} />
        </Part>
      ))}
    </Part>
  );
}

export function ProverFront({ p, s }: { p: Print; s: Sys }) {
  const f = proverFront(p.w, s, p.size);
  const st = f.standing;
  return (
    <>
      <span className="ipc-id">
        <Name p={p} name={f.name} />
        <span className="ipc-st">
          {f.publisher ? <Pub pub={f.publisher} /> : null}
          <Part p={p} name="standing" className="ipc-stc" k="st">
            {st.passed ? null : <Missing st={st} />}
          </Part>
          {f.lacks ? <Lacking p={p} lacks={f.lacks} /> : null}
        </span>
      </span>
      <Field p={p} part="proving" k="lead" back={false} passed={st.passed} sentence={f.proving} model={f.on} />
      <Figs p={p} row={f.figs} two={false} />
      <Criteria p={p} list={f.criteria} />
      <Foot
        p={p}
        right={
          f.newer ? (
            <Part p={p} name="version" className="ipc-newer ipc-d">
              {f.newer}
            </Part>
          ) : null
        }
        date={!f.newer}
      />
    </>
  );
}
