/* The head of a prover's page (standing.ts): the standing as the title, the stated security level and the figures an
   incomplete row lacks beside the position, the card's own figure (the total multiple) restated with what the card does
   not print, the proving multiple one size down, then the facts. */
import type { Ref } from 'react';
import { href, model as modelAddr, prover as proverAddr } from '../../app/addr';
import { A } from '../../frame/link';
import { Standing } from '../../frame/pieces';
import { assertNever } from '../../lib/assert';
import { cx } from '../../lib/cx';
import { F, FigOf, Out, Rec, T, Term } from './bits';
import type { Ctx } from './ctx';
import { useLit } from './Sec';
import { type Claim, type Fact, factsOf, headView, type NamePart, type Rank } from './standing';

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
  if (rank.kind === 'place')
    return (
      <p className="prover-rank">
        <b>{rank.position}</b>
        <span className="d">{T(rank.of)}</span>
      </p>
    );
  return (
    <p className={cx('prover-rank is-none', lit('position') && 'is-lit')} data-part="position">
      <span className="d">{T(rank.words)}</span>
    </p>
  );
}

/* a multiple: its rule's words over it, its figure (or why there is none) with "serving it" */
function ClaimFig({ claim, size }: { claim: Claim; size: 'is-l' | 'is-m' }) {
  return (
    <p className="prover-claim-fig">
      {claim.n == null ? <FigOf o={claim.o} kind="x" cls={size} /> : <F n={claim.n} u="×" cls={size} />}
      {claim.n == null ? null : <span className="label">vs. serving</span>}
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
    case 'Scope':
      return (
        <>
          <Term word="further reply">further reply</Term>
          {', excluding one-time work'}
          <span className="prover-sub">{T(f.words)}</span>
        </>
      );
    case 'Earlier version':
      return f.versions.map((v) => (
        <A key={v.id} className="lnk prover-older" href={proverAddr(v.id)}>
          {v.name}
        </A>
      ));
    case 'Version':
      return (
        <>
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
  const cause = h.cause ? <p className="prover-sub">{T(h.cause)}</p> : null;
  return (
    <header className="prover-head" ref={ref}>
      <div className="prover-title">
        <h1 className={cx('h1 prover-name', lit('name') && 'is-lit')} data-part="name">
          {s.name}
        </h1>
        <RankLine rank={h.rank} />
        <p className={cx('prover-standing', lit('standing') && 'is-lit')} data-part="standing">
          <Standing passed={s.passed} standing={s.standing} />
          <span>{T(h.standing)}</span>
        </p>
        {h.missing.length ? (
          <ul className="prover-missing">
            {h.missing.map((m) => (
              <li key={m} className="prover-sub">
                {T(m)}
              </li>
            ))}
          </ul>
        ) : null}
        <p className="prover-security prover-sub">
          <Term word="security level">Stated security</Term>
          {T(`: ${h.security ?? 'not read at the pin'}`)}
        </p>
      </div>
      <div className="prover-claims">
        <div className={cx('prover-claim is-lead', lit('proving') && 'is-lit')} data-part="proving">
          <p className="label">{h.lead.n == null ? 'Proving vs serving' : 'Proving one reply'}</p>
          <ClaimFig claim={h.lead} size="is-l" />
          {h.lead.n == null ? cause : <p className="prover-terms">{T(h.lead.span)}</p>}
          <p className={cx('prover-terms', lit('replies-per-proof') && 'is-lit')} data-part="replies-per-proof">
            {T(h.per)}
          </p>
        </div>
        <div className={cx('prover-claim is-second', lit('total') && 'is-lit')} data-part="total">
          <p className="label">{h.total.n == null ? 'Cost vs serving' : 'Generating and proving one reply'}</p>
          <ClaimFig claim={h.total} size="is-m" />
          {h.total.n == null ? cause : <p className="prover-sub">{T(h.total.span)}</p>}
          {h.sum ? <p className="prover-sub">{T(h.sum)}</p> : null}
          {h.rate ? <p className="prover-sub">{T(h.rate)}</p> : null}
        </div>
      </div>
      <dl className="prover-facts">
        {facts.map((f) => {
          const part = partOf(f);
          return (
            <div
              key={f.k}
              data-part={part}
              className={cx(f.k === 'Version' && 'is-wide', lit(part) && 'is-lit') || undefined}
            >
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
