/* The home: the provers by model. Each model a band with its two figures and its hand of cards (./Hand.tsx); a hand
   that would be a wall is stacked under a pile of "more provers" and filed when opened (?open=<model>); the hands follow
   one order (?order=size|verify); the systems not run are a pile, in the last row when there is room, else one band
   under the table.

   Layout: from the markup and provers.css alone, right in the first frame at every width. The width of a card and the
   cards a row holds are the CSS's (--provers-cw, --provers-per), read back (./measure.ts) for what the view does
   differently by them: the strip the pointer draws out, the card that takes the focus, the moves. */
import { getRouteApi } from '@tanstack/react-router';
import { useLayoutEffect, useRef, useState } from 'react';
import { learn } from '../../app/addr';
import { useKeys } from '../../app/keys';
import { useLayout } from '../../app/layout';
import { back, go, prev, up, url } from '../../app/nav';
import { frame } from '../../app/store';
import { Card, type CardHandle } from '../../card';
import { A } from '../../frame/link';
import { vars } from '../../lib/vars';
import { homeHref, ORDERS, type Order } from './def';
import { ModelHand } from './Hand';
import { useTable } from './measure';
import { famOf, formOf, handOf, handSizes, ORDER, SITE } from './model';
import { dealHome, handsBefore, keepPileFocus, layHand, useBefore } from './moves';
import { Top } from './parts';

const route = getRouteApi('/');
const rootApi = getRouteApi('__root__');

export function Home() {
  const { p } = route.useLoaderData();
  const { board: B, view } = rootApi.useLoaderData();
  const [from] = useState(() => frame().from);
  const root = useRef<HTMLDivElement>(null);
  const table = useRef<HTMLDivElement>(null);
  const aside = useRef<HTMLElement>(null);
  const handles = useRef(new Map<HTMLElement, CardHandle>());
  /* each model's hand, by the model's id */
  const rows = useRef(new Map<string, HTMLDivElement>());
  const t = useTable(table);
  const many = B.rungs.some((r) => r.systems.length > 1);
  const hands = B.rungs.map((r) => ({ r, h: handOf(B, r, p.order, p.open === r.id) }));
  /* a change of order or of the hand open: the hands as they were, and as they are now laid */
  const change = useBefore(p, (was) => ({ was, now: p, per: t.per, hands, ...handsBefore(rows.current) }));

  /* the first drawing: dealt out of the bands */
  useLayoutEffect(() => {
    if (root.current) dealHome(root.current, rows.current.values(), handles.current, from);
  }, [from]);
  /* the window changed size: the focus stays on the pile shown */
  useLayout(() => {
    if (aside.current) keepPileFocus(aside.current);
  });
  /* each hand that changed is laid again */
  useLayoutEffect(() => {
    if (!change) return;
    const { was, now, per } = change;
    if (was.open !== now.open && aside.current) keepPileFocus(aside.current);
    const moved = was.order !== now.order;
    for (const { r, h } of change.hands) {
      const row = rows.current.get(r.id);
      if (!row || (!moved && (was.open === r.id) === (now.open === r.id))) continue;
      layHand({
        row,
        form: formOf(h.n, per, now.open === r.id),
        moved,
        focus: change.focus === r.id ? { spot: Math.max(1, per - 1) } : null,
        before: change,
        rung: r.id,
        handles: handles.current,
      });
    }
  }, [change]);

  /* the way back: a hand put away, else Provers */
  const closeHand = (): void => {
    const to = homeHref(p.order, null);
    const was = prev();
    if (!was || was === to) up(to);
    else go(to, { replace: true });
  };
  useKeys([
    [
      'Escape',
      () => {
        if (p.open) closeHand();
        else back();
        return undefined;
      },
    ],
  ]);
  const reg = (h: CardHandle | null): void => {
    if (h?.el) handles.current.set(h.el, h);
  };

  return (
    <div className="page provers provers-home" ref={root}>
      <Top
        at={{ k: 'home' }}
        from={from}
        title={(h1) => (
          <h1 {...h1} className="h1">
            {SITE.h1}
          </h1>
        )}
        under={<p className="prose provers-lede">{view.learn.lead || SITE.lede}</p>}
        after={
          <>
            {many ? <Orders order={p.order} open={p.open} /> : null}
            <A className="lnk" href={learn('criteria')}>
              How we score
            </A>
          </>
        }
      />
      <div className={`provers-table ${vars(handSizes(B.rungs))}`.trim()} ref={table}>
        {hands.map(({ r, h }) => (
          <ModelHand
            key={r.id}
            r={r}
            h={h}
            order={p.order}
            open={p.open === r.id}
            table={t}
            keyed={famOf(from) !== 'm'}
            reg={reg}
            rowRef={(el) => {
              if (el) rows.current.set(r.id, el);
              else rows.current.delete(r.id);
            }}
            onClose={closeHand}
          />
        ))}
        <section ref={aside} className="provers-model provers-aside" aria-label="Systems not run">
          {/* the pile in the last row, and the band under the table: the CSS shows one (provers.css) */}
          <div className="provers-pilei">
            {(['table', 'mini'] as const).map((size) => (
              <Card
                key={size}
                kind="pile"
                data={{ count: B.notRun.length, label: 'systems not run' }}
                size={size}
                data-key="pile:not-run"
                ref={reg}
                onClick={(e) => go('/not-run', { from: e.currentTarget })}
              />
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

/* the orders of the hands; another order is the same screen: no step of the history */
function Orders({ order, open }: { order: Order; open: string | null }) {
  return (
    <div className="provers-order">
      <span className="label" id="provers-ol">
        Sort by
      </span>
      <fieldset className="seg" aria-labelledby="provers-ol">
        {ORDERS.map((k) => (
          <OrderLink key={k} k={k} on={k === order} to={homeHref(k, open)} />
        ))}
      </fieldset>
    </div>
  );
}
function OrderLink({ k, on, to }: { k: Order; on: boolean; to: string }) {
  return (
    <a
      className="btn"
      data-order={k}
      href={url(to)}
      aria-current={on ? 'true' : undefined}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
        e.preventDefault();
        e.stopPropagation();
        go(to, { replace: true });
      }}
    >
      {ORDER[k].name}
    </a>
  );
}
