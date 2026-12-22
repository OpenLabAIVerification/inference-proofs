/* The head of a prover's page (standing.ts): one sentence that says what the card's figure means, then the facts. What
   has not passed, and what is missing, stands before it. */
import type { Ref } from 'react';
import { href, model as modelAddr, prover as proverAddr } from '../../app/addr';
import { A } from '../../frame/link';
import { Standing } from '../../frame/pieces';
import { assertNever } from '../../lib/assert';
import { cx } from '../../lib/cx';
import { Out, Rec, T } from './bits';
import type { Ctx } from './ctx';
import { useLit } from './Sec';
import { type Fact, factsOf, headView, type NamePart, type Rank } from './standing';

function Name({ parts }: { parts: NamePart[] }) {
  return parts.map((p) =>
    p.whole ? (
      <span key={p.at} className="prover-nw">
        {T(p.text)}
      </span>
    ) : (
      T(p.text)
    ),
  );
}

function RankLine({ rank }: { rank: Rank }) {
  const lit = useLit();
  if (!rank) return null;
  if (rank.kind === 'earlier')
    return (
      <p className={cx('prover-rank is-none is-earlier', lit('version') && 'is-lit')} data-part="version">
        <span className="d">Earlier version</span>
        <A className="lnk" href={proverAddr(rank.newer.id)}>{`See ${rank.newer.name}`}</A>
      </p>
    );
  return (
    <p className={cx('prover-rank is-none', lit('position') && 'is-lit')} data-part="position">
      <span className="d">{T(rank.words)}</span>
    </p>
  );
}

function FactValue({ f }: { f: Fact }) {
  switch (f.k) {
    case 'Model':
      return (
        <>
          <A className="lnk" href={modelAddr(f.rung)}>
            <Name parts={f.name} />
          </A>
          <span className="prover-sub">{T(f.words)}</span>
        </>
      );
    case 'Source':
      return f.source ? (
        <>
          <Out href={f.source.href}>{f.source.text}</Out>
          <span className="prover-sub">{T(f.source.at)}</span>
        </>
      ) : (
        <span className="muted">not stated</span>
      );
    case 'Paper':
      return <Out href={f.href}>PDF (pinned commit)</Out>;
    case 'Earlier version':
      return f.versions.map((v) => (
        <A key={v.id} className="lnk prover-older" href={proverAddr(v.id)}>
          {v.name}
        </A>
      ));
    case 'Version':
      return (
        <>
          <span>
            <Out href={String(f.pin.url)}>{`PR #${f.pin.pull}`}</Out>
            {f.pin.merged ? null : ' · not merged upstream'}
            {f.pin.by_owner ? (
              <>
                {' · '}
                <A className="lnk" href={href('about')}>
                  by this project’s owner
                </A>
              </>
            ) : null}
          </span>
          <span className="prover-sub">
            {T(f.upstream)}
            <Rec path={String(f.pin.record)} />
            {')'}
          </span>
        </>
      );
    default:
      return assertNever(f);
  }
}
const partOf = (f: Fact): string | undefined => ('part' in f ? f.part : undefined);

export function Head({ c, ref }: { c: Ctx; ref?: Ref<HTMLElement> }) {
  const { s } = c;
  const h = headView(c);
  const facts = factsOf(c);
  const lit = useLit();
  return (
    <header className="prover-head" ref={ref}>
      <h1 className={cx('h1 prover-name', lit('name') && 'is-lit')} data-part="name">
        {s.name}
      </h1>
      <RankLine rank={h.rank} />
      {s.passed ? null : (
        <p className={cx('prover-standing', lit('standing') && 'is-lit')} data-part="standing">
          <Standing passed={s.passed} standing={s.standing} />
          <span>{T(h.standing)}</span>
        </p>
      )}
      {h.missing.length ? (
        <ul className="prover-missing">
          {h.missing.map((m) => (
            <li key={m} className="prover-sub">
              {T(m)}
            </li>
          ))}
        </ul>
      ) : null}
      {h.say ? (
        <p className="prover-say d">
          <span>{`1 second of serving ${h.say.model} `}</span>
          <span>
            {'takes '}
            <b>{h.say.takes}</b>
            {' to prove'}
          </span>
        </p>
      ) : null}
      <dl className="prover-facts">
        {facts.map((f) => {
          const part = partOf(f);
          return (
            <div key={f.k} data-part={part} className={lit(part) ? 'is-lit' : undefined}>
              <dt className="label">{f.k}</dt>
              <dd>
                <FactValue f={f} />
              </dd>
            </div>
          );
        })}
      </dl>
    </header>
  );
}
