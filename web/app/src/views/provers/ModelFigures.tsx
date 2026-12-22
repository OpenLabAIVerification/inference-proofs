/* A model's page of figures (./figures.ts): serving one reply in held GPU-seconds; where the board holds them, the replies served at
   once and the share of same tokens; the provers run on it. */
import { getRouteApi } from '@tanstack/react-router';
import type { RefObject } from 'react';
import type { Rung } from '../../data/ip';
import { A } from '../../frame/link';
import { ProverCard } from '../../frame/ProverCard';
import { Fig } from '../../frame/pieces';
import { fmt, sig, whole } from '../../lib/format';
import { vars } from '../../lib/vars';
import { type Figures, fidAt, figures } from './figures';
import { NilFig } from './parts';

const rootApi = getRouteApi('__root__');

export function ModelFigures({
  r,
  bodyRef,
  h1Ref,
}: {
  r: Rung;
  bodyRef: RefObject<HTMLDivElement | null>;
  h1Ref: RefObject<HTMLHeadingElement | null>;
}) {
  const { board: B } = rootApi.useLoaderData();
  const fg = figures(B, r);
  return (
    <div className="provers-mbody" ref={bodyRef}>
      <h1 className="h1" tabIndex={-1} data-autofocus="" ref={h1Ref}>
        {r.model}
      </h1>
      <p className="label provers-mmeta">{fg.meta}</p>
      <ServingOne s={fg.serving} prompt={B.ip.request.prompt_tokens} reply={B.ip.request.output_tokens} />
      {/* the serving ladder: replies per GPU-second by replies served at once */}
      {fg.ladder.length ? (
        <section className="provers-sec">
          <h2 className="h3">Concurrent requests</h2>
          <p className="label">{fg.ladderOn}</p>
          <ol className={`provers-lad ${vars({ '--n': fg.ladder.length })}`}>
            {fg.ladder.map((l) => (
              <li key={l.concurrency} className={l.on ? 'is-on' : ''} aria-current={l.on ? 'true' : undefined}>
                <span className="provers-lv">{l.rps == null ? 'failed' : sig(l.rps)}</span>
                <i className={vars({ '--f': l.f.toFixed(4) })} />
                <span className="provers-lc">{whole(l.concurrency)}</span>
                {l.on ? <span className="provers-lf label">full load</span> : null}
              </li>
            ))}
          </ol>
        </section>
      ) : null}
      {fg.fid ? <SameTokens fid={fg.fid} /> : null}
      <section className="provers-sec">
        <h2 className="h3">{r.systems.length ? 'Provers tested' : 'No provers yet'}</h2>
        <div className="provers-on">
          {r.systems.map((s) => {
            const sys = B.system(s.id);
            return sys ? <ProverCard key={s.id} system={sys} size="mini" /> : null;
          })}
        </div>
      </section>
    </div>
  );
}

/* one reply's serving cost in held GPU-seconds; a model with no serving run says why */
function ServingOne({ s, prompt, reply }: { s: Figures['serving']; prompt: number; reply: number }) {
  if (s.kind === 'none')
    return (
      <section className="provers-sec">
        <h2 className="h3">Baseline serving</h2>
        <p className="provers-nilp">
          <NilFig word="not measured" />
          <span className="label">{s.cause}</span>
        </p>
      </section>
    );
  return (
    <section className="provers-sec">
      <h2 className="h3">Baseline serving</h2>
      <p className="label">{`Cost for ${prompt} prompt tokens and ${reply} reply tokens`}</p>
      <p className="provers-nilp">
        <Fig text={s.held} />
      </p>
    </section>
  );
}

/* the share of same tokens, as a prover's page draws it: a square on a dotted line, the prover's full in the model's
   ink, the copies hollow */
function SameTokens({ fid }: { fid: NonNullable<Figures['fid']> }) {
  return (
    <section className="provers-sec">
      <h2 className="h3">{fid.title}</h2>
      <p className="label">{`Reply tokens matching the original model (${fid.lo}% to 100%)`}</p>
      <ul className={`provers-fid ${vars({ '--ticks': fid.ticks.length - 1 })}`}>
        <li className="provers-fax" aria-hidden="true">
          <span />
          <span />
          <span className="provers-ft">
            {fid.ticks.map((t) => (
              <em key={t.v} className={`${t.at === 'mid' ? '' : `is-${t.at}`} ${vars({ '--provers-l': t.left })}`}>
                {t.text}
              </em>
            ))}
          </span>
        </li>
        {fid.rows.map((x) => (
          <li key={x.key} className={x.s ? 'is-prover' : ''}>
            {x.s ? (
              <A className="provers-fn" href={`/p/${x.s.id}/criteria/fidelity`} title={x.name} aria-label={x.name}>
                {x.name}
              </A>
            ) : (
              <span className="provers-fn">{x.name}</span>
            )}
            <Fig text={fmt.pct(x.pct)} />
            <span className="provers-ft">
              <i className={`provers-fq ${vars({ '--provers-l': fidAt(fid.lo, x.pct) })}`} />
            </span>
          </li>
        ))}
      </ul>
      {fid.none ? <p className="label provers-nof">{fid.none}</p> : null}
    </section>
  );
}
