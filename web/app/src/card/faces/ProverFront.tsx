/* The front of a prover's card: its name, who publishes it and its standing, the model it ran, the cost of proving one
   reply against serving it (STANDARD.md §4.2 #5), three figures, the five criteria with their grades, the imprint.
   Shown, not told (web/DEPTH.md): a passed card prints no chip, its filled field says it; a card not passed prints its
   chip beside the publisher and what is missing in the header. The model names the cost band. */

import { criterion, type Sys } from '../model';
import type { Place, ProverFrontView, Publisher } from '../model/prover';
import { proverFront } from '../model/prover';
import { Chip } from './Chip';
import { Field } from './Field';
import { Figs } from './Figs';
import { Foot } from './Foot';
import { Name } from './Name';
import { Part, type Print } from './Part';

function Rank({ p, place }: { p: Print; place: Place }) {
  return (
    <Part p={p} name="position" className="ipc-rank ipc-d" k="rank">
      {place.word ? <b>{place.word}</b> : null}
      <span className="ipc-full">{place.long}</span>
      <span className="ipc-brief">{place.short}</span>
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
            {st.passed ? null : <Chip passed={st.passed} word={st.word} />}
          </Part>
        </span>
        {f.place || !st.passed ? (
          <span className="ipc-on ipc-prover-detail">
            {f.place ? (
              <Rank p={p} place={f.place} />
            ) : (
              <>
                <span className="ipc-det ipc-d is-long">{st.long}</span>
                <span className="ipc-det ipc-d is-mid">{st.mid}</span>
                <span className="ipc-det ipc-d is-short">{st.short}</span>
              </>
            )}
          </span>
        ) : null}
      </span>
      <Field p={p} part="proving" k="lead" back={false} passed={st.passed} sentence={f.proving} model={f.on} />
      <Figs p={p} row={f.figs} two={false} />
      <Criteria p={p} list={f.criteria} />
      <Foot p={p} right="" date />
    </>
  );
}
