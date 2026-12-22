/* What stands under the drawing on a step: the call, the terms it names, what it means, a note, the rule (a fold whose
   state is in the address) and the ways deeper. */
import type { Ref } from 'react';
import { A } from '../../frame/link';
import { assertNever } from '../../lib/assert';
import { Call } from './Call';
import type { Body, Rule } from './lines';
import { Rich } from './Rich';

function RuleOf({ rule }: { rule: Rule }) {
  switch (rule.k) {
    case 'check':
      return (
        <dl className="learn-rule">
          <div>
            <dt>Passes when</dt>
            <dd>
              <Rich r={rule.passes} />
            </dd>
          </div>
          <div>
            <dt>Fails when</dt>
            <dd>
              <Rich r={rule.fails} />
            </dd>
          </div>
        </dl>
      );
    case 'grade':
      return (
        <>
          {rule.reason ? (
            <p>
              <b>{rule.reason.name}</b> <Rich r={rule.reason.r} />
            </p>
          ) : null}
          <dl className="learn-rule">
            {rule.grades.map((g) => (
              <div key={g.name} className={g.on ? 'is-on' : undefined}>
                <dt>{g.name}</dt>
                <dd>
                  <Rich r={g.r} />
                </dd>
              </div>
            ))}
          </dl>
        </>
      );
    default:
      return assertNever(rule);
  }
}

type Props = {
  body: Body;
  /* the rule is open (the address says so); onRule: the reader opened or closed it */
  open: boolean;
  onRule(open: boolean): void;
  ref?: Ref<HTMLDivElement>;
};

export function StepText({ body, open, onRule, ref }: Props) {
  return (
    <div className="learn-below" ref={ref}>
      <div className="learn-call" aria-live="polite">
        <Call lines={body.call} />
      </div>
      {body.terms.length ? (
        <p className="learn-terms">
          <span className="label">Terms</span>
          {body.terms.map((t) => (
            <Rich key={t.key} r={t.r} />
          ))}
        </p>
      ) : null}
      {body.mean.length ? (
        <div className="learn-means">
          {body.mean.map((m) => (
            <p key={m.key} className="learn-mean">
              <Rich r={m.r} />
            </p>
          ))}
        </div>
      ) : null}
      {body.note ? <p className="learn-note label">{body.note}</p> : null}
      {body.rule ? (
        <details
          className="disclosure learn-why"
          open={open}
          onToggle={(e) => {
            if (e.currentTarget.open !== open) onRule(e.currentTarget.open);
          }}
        >
          <summary>
            <span>{body.rule.label}</span>
          </summary>
          <div className="learn-whyb">
            <RuleOf rule={body.rule} />
          </div>
        </details>
      ) : null}
      <p className="learn-deep">
        {body.deep.map((d) => (
          <A key={d.to} className="lnk" href={d.to}>
            {d.label}
          </A>
        ))}
      </p>
    </div>
  );
}
