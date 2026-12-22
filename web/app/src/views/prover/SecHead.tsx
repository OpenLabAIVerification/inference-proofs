/* The head of a section: its name (the target of its tab: dom.ts focusHeading gives it the focus when the tab is
   followed), its step of Learn, and what it covers. */
import type { ReactNode } from 'react';
import { learn as learnAddr } from '../../app/addr';
import { A } from '../../frame/link';
import type { Section } from './def';

/* where each section's link leads: its step of Learn */
const LEARN: Readonly<Record<Section, string>> = {
  cost: 'proving',
  criteria: 'criteria',
  runs: 'run-check',
};

export function SecHead({
  id,
  k,
  name,
  meta,
}: {
  /* the prover */
  id: string;
  k: Section;
  name: string;
  meta?: ReactNode;
}) {
  return (
    <>
      <header className="prover-sh">
        <h2 className="h2" id={`prover-h-${k}`} tabIndex={-1}>
          {name}
        </h2>
        <p className="prover-sh-to">
          <A className="lnk" href={learnAddr(LEARN[k], id)} aria-label={`Learn: ${name.toLowerCase()}`}>
            Learn
          </A>
        </p>
      </header>
      {meta ? <div className="prover-meta">{meta}</div> : null}
    </>
  );
}
