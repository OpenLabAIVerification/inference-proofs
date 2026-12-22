/* A model on the home's table: its band with its two figures, and its hand of cards. The hand carries its form at each
   count of cards a row holds (model.ts handOf): the CSS shows the one of the row (provers.css). A filed hand: the
   pointer run down a column draws each card out in turn. */
import { useState } from 'react';
import { go } from '../../app/nav';
import { Card, type CardHandle, ink, useCardWorld } from '../../card';
import { val } from '../../card/model';
import type { Rung } from '../../data/ip';
import { CriteriaCard } from '../../frame/ProverCard';
import { Fig } from '../../frame/pieces';
import { cardFmt, fmt, params } from '../../lib/format';
import { vars } from '../../lib/vars';
import { homeHref, type Order } from './def';
import { pointIn, type Table } from './measure';
import { formOf, type Hand, handVars, raisedAt, stackMax } from './model';
import { inked, ModelBand, NilFig } from './parts';

export function ModelHand({
  r,
  h,
  order,
  open,
  table,
  keyed,
  reg,
  rowRef,
  onClose,
}: {
  r: Rung;
  h: Hand;
  order: Order;
  /* this model's hand is open (?open=) */
  open: boolean;
  table: Table;
  /* the band travels to the model's card */
  keyed: boolean;
  reg: (h: CardHandle | null) => void;
  rowRef: (el: HTMLDivElement | null) => void;
  onClose: () => void;
}) {
  const w = useCardWorld();
  const [raised, setRaised] = useState<string | null>(null);
  const g = val(r.serving.seconds);
  const form = formOf(h.n, table.per, open);
  const ids = h.cards.map((c) => c.s.id);
  const openIt = (from: HTMLElement): void => go(homeHref(order, r.id), { from });
  return (
    <section
      className={`provers-model${h.n > 1 ? ' is-wide' : ''}${open ? ' is-open' : ''} ${inked(ink(w, r))} ${vars({ '--provers-smax': stackMax(h) })}`}
      aria-label={r.model}
    >
      <header className="provers-mh">
        <div className="provers-mn">
          <ModelBand id={r.id} model={r.model} keyed={keyed} />
          <button
            className="btn provers-all"
            type="button"
            aria-pressed={open ? 'true' : 'false'}
            onClick={(e) => (open ? onClose() : openIt(e.currentTarget))}
          >
            {`All ${r.systems.length} provers`}
          </button>
        </div>
        <dl className="provers-mf">
          <div>
            <dt className="label">parameters</dt>
            <dd>
              <Fig text={params(r.parameters_total)} />
            </dd>
          </div>
          <div>
            <dt className="label">
              Baseline
              <br />
              serving
            </dt>
            {/* rounded as on the cards under it, its four digits in its title */}
            <dd title={g == null ? undefined : fmt.gpus(g)}>
              {g == null ? <NilFig word="not measured" /> : <Fig text={cardFmt.gpus(g)} />}
            </dd>
          </div>
        </dl>
      </header>
      <div
        className={`provers-hand ${vars(handVars(h))}`}
        ref={rowRef}
        onPointerMove={(e) => {
          if (form.kind !== 'filed' || e.pointerType === 'touch') return;
          const id = raisedAt({ ...pointIn(e.currentTarget, e), cw: table.cw, rows: form.rows, ids });
          if (id !== raised) setRaised(id);
        }}
        onPointerLeave={() => setRaised(null)}
      >
        {h.cards.map((c) => (
          <CriteriaCard
            key={c.s.id}
            system={c.s}
            size="table"
            ref={reg}
            className={form.kind === 'filed' && raised === c.s.id ? 'is-up' : undefined}
            data-lead={c.lead ?? undefined}
            data-whole={c.lead ? c.whole.join(' ') : undefined}
          />
        ))}
        {/* the pile of a stacked hand, one for each count of cards a row holds at which the hand is stacked */}
        {h.forms.map(({ per, form: f }) =>
          f.kind === 'stacked' ? (
            <Card
              key={`more ${per}`}
              kind="pile"
              data={{ count: f.more, label: 'more provers' }}
              size="table"
              data-per={per}
              ref={reg}
              onClick={(e) => openIt(e.currentTarget)}
            />
          ) : null,
        )}
        {h.n ? null : (
          <div className="provers-none empty">
            <span className="d">No provers yet</span>
          </div>
        )}
      </div>
    </section>
  );
}
