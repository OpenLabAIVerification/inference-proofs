/* A prover's card that opens its page: the card with the key that lets it travel
   (data-key="card:<id>"), and a click that opens the prover's page, the card flying from where it is. A drag across the
   card is not a click (the pointer came up more than 6 px from where it went down); with Cmd, Ctrl, Shift or the
   middle button the page opens in another tab, as a link would. open={false} leaves the click to the caller.

   CriteriaCard is the full card whose criteria lead to their explanation, and whose last line, on an earlier version,
   leads to the current one: a click on a criterion's row opens that
   criterion on the prover's page, and a link a criterion says the same to the keys and to a screen reader. The row
   pointed at, or whose link holds the keys, lies under the card's foil. A click elsewhere does what the card does. */
import { type MouseEvent, useRef, useState } from 'react';
import { criterion, key, prover } from '../app/addr';
import type { BoardSystem } from '../app/board';
import { go, url } from '../app/nav';
import { Card, type CardOptions, criterionPart, type FullCardOptions, partClicked, replacedBy } from '../card';
import { A } from './link';

const tab = (address: string): void => {
  window.open(url(address), '_blank', 'noopener');
};
const newTab = (e: MouseEvent): boolean => e.metaKey || e.ctrlKey || e.shiftKey;

type Own = { system: BoardSystem; open?: boolean };
type Props = CardOptions<'prover'> &
  Own & {
    /* where a click on a part of the card leads, when not to the prover's page */
    partHref?: (part: string) => string | null;
  };

export function ProverCard({ system, open = true, partHref, onClick, onPointerDown, onAuxClick, ...rest }: Props) {
  const down = useRef<{ x: number; y: number } | null>(null);
  /* the address the click asks for by the part it is on: null on the rest of the card */
  const asked = (e: MouseEvent<HTMLElement>): string | null => {
    const part = partHref ? partClicked(e)?.dataset['part'] : undefined;
    return part && partHref ? partHref(part) : null;
  };
  return (
    <Card
      kind="prover"
      data={system}
      data-key={key('card', system.id)}
      {...rest}
      onPointerDown={(e) => {
        down.current = { x: e.clientX, y: e.clientY };
        onPointerDown?.(e);
      }}
      onClick={(e) => {
        const to = asked(e);
        if (!to) {
          onClick?.(e);
          if (!open || e.defaultPrevented) return;
        }
        const d = down.current;
        down.current = null;
        if (e.detail > 0 && d && Math.hypot(e.clientX - d.x, e.clientY - d.y) > 6) return;
        const address = to ?? prover(system.id);
        if (newTab(e)) {
          tab(address);
          return;
        }
        go(address, { from: e.currentTarget });
      }}
      onAuxClick={(e) => {
        onAuxClick?.(e);
        const to = asked(e);
        if ((open || to) && e.button === 1) {
          e.preventDefault();
          tab(to ?? prover(system.id));
        }
      }}
    />
  );
}

export function CriteriaCard({ system, mark = null, onPart, ...rest }: FullCardOptions & Own) {
  /* the part pointed at, or whose link holds the keys */
  const [at, setAt] = useState<string | null>(null);
  /* the parts of the front that lead somewhere of their own, in the order of the print */
  const links: { part: string; to: string; said: string }[] = system.criteria.map((c) => ({
    part: criterionPart(c),
    to: criterion(system.id, c.name),
    said: `${c.name}: ${c.grade}`,
  }));
  if (system.newer) links.push({ part: 'version', to: prover(system.newer.id), said: replacedBy(system.newer) });
  const hrefs = new Map(links.map((l) => [l.part, l.to]));
  return (
    <ProverCard
      {...rest}
      system={system}
      mark={at ?? mark}
      onPart={(part, side) => {
        setAt(part != null && hrefs.has(part) ? part : null);
        onPart?.(part, side);
      }}
      partHref={(part) => hrefs.get(part) ?? null}
    >
      {/* these parts are printed on the front */}
      {rest.side === 'back'
        ? null
        : links.map((l) => (
            <A
              key={l.part}
              className="ipc-go"
              href={l.to}
              aria-label={l.said}
              onFocus={() => setAt(l.part)}
              onBlur={() => setAt(null)}
              onClick={(e) => {
                /* the link's own click: the card under it does not hear it. With a key held it opens as any link */
                e.stopPropagation();
                if (newTab(e)) return;
                e.preventDefault();
                go(l.to, { from: e.currentTarget.closest<HTMLElement>('.ipc') });
              }}
            />
          ))}
    </ProverCard>
  );
}
