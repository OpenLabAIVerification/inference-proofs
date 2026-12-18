/* The hub and the steps of one request: the prover field, the rail and the row of tabs, the drawing, what the step
   says under it, and the card's column (the card printed as far as the step, the turn, Back and Next). The address is
   the state: a step is one entry of the history, Previous the way back; a turn, another prover, the rule opened or
   closed replace the address. */
import { useMemo, useRef, useState } from 'react';
import { prover as proverAddr } from '../../app/addr';
import { useKeys } from '../../app/keys';
import { scrollTo } from '../../app/motion';
import { go, up } from '../../app/nav';
import { type CardHandle, ink, parts } from '../../card';
import { A } from '../../frame/link';
import { ProverCard } from '../../frame/ProverCard';
import { TurnIcon } from '../../frame/pieces';
import { vars } from '../../lib/vars';
import { Drawing } from './Drawing';
import { proverOf, stepHref } from './def';
import { drawing } from './draw';
import { Final } from './Final';
import { floorOf, focusRow, useArrival, useFocusKeeper } from './focus';
import { HubBelow, HubHead } from './Hub';
import { CH, ctx } from './kinds';
import { Picker } from './Picker';
import { enclosing, printedPartAt, usePress } from './press';
import { Rail } from './Rail';
import { StepNav } from './StepNav';
import { StepText } from './StepText';
import { Strip } from './Strip';
import { chapters, groups, hrefs, naturalSide, nav, type Side, screenOf, stripParts } from './screen';
import { slot, sources } from './sources';
import { useLearn } from './useLearn';
import { useMoves } from './useMoves';

export function Walk() {
  const { board, view, d, w, S, T, M } = useLearn();
  const { p, search: q } = d;
  const L = view.learn;
  const first = board.systems[0];
  const sys = proverOf(board, q.prover);
  if (!sys || !first) throw new Error('Learn needs a prover on the board');
  const c = useMemo(() => ctx(sys), [sys]);
  const sc = screenOf(S, p.at === 'hub' ? 'hub' : 'step', p.step);
  const st = sc.k === 'step' ? sc.st : null;
  const sd: Side = q.side === 'back' || q.side === 'front' ? q.side : naturalSide(S, sc);
  const open = sc.k === 'step' && q.open === 'rule';
  const H = hrefs(S, sc, sys, first);
  const body = st ? M.body(st, c) : null;
  const hero = body?.call.find((l) => l.k === 'hero');
  const key = `${sc.k}/${sc.i}/${sys.id}`;
  const D = useMemo(() => drawing(M.NP, M.NR), [M.NP, M.NR]);

  const root = useRef<HTMLDivElement>(null);
  const draw = useRef<HTMLDivElement>(null);
  const below = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const cardBox = useRef<HTMLDivElement>(null);
  const navEl = useRef<HTMLElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const card = useRef<CardHandle>(null);
  const press = usePress();
  const refocus = useFocusKeeper(root);
  useArrival(root);
  const places = () => ({
    root: root.current,
    card: card.current?.el ?? null,
    below: below.current,
    strip: strip.current,
    nav: navEl.current,
  });
  const mv = useMoves({
    S,
    w,
    c,
    sys,
    sc,
    sd,
    open,
    same: (side, op) => H.same(sys.id, side, op),
    hero: hero?.k === 'hero' ? hero.fig : null,
    press,
    places,
    card,
    draw,
    head,
    refocus,
  });

  /* the last step: one row a thing printed on the card's side up; the row pointed at, on this screen */
  const item = { kind: 'prover' as const, data: sys };
  const rows = sc.k === 'final' ? sources(T, d.words, w, c, mv.side, parts(w, item, 'hand')[mv.side]) : [];
  const [pointedAt, setPointedAt] = useState<{ at: string; part: string } | null>(null);
  const pointed = pointedAt?.at === key ? pointedAt.part : null;
  function point(part: string | null, fromCard = false): void {
    if (sc.k !== 'final') return;
    const row = rows.find((r) => r.part === part) ?? rows.find((r) => r.part === enclosing(card.current, part));
    setPointedAt(row ? { at: key, part: row.part } : null);
    if (!fromCard) mv.pointAt(row?.part ?? null);
  }

  /* ---------- keys ---------- */
  const N = nav(S, c, sc, H, L.title);
  const cur = sc.k === 'hub' ? 0 : sc.st.ch;
  const stepBy = (dd: number): void => {
    if (!N) {
      if (dd > 0) go(H.step(0));
      return;
    }
    if (dd < 0) up(N.prev.to);
    else if (N.next.k === 'step') go(N.next.to);
  };
  const chapter = (dd: number): void => {
    if (sc.k === 'hub') {
      stepBy(dd);
      return;
    }
    const ch = cur + dd;
    if (ch >= 0 && ch < CH.length) go(H.step(S.chapterStart(ch, c)));
  };
  const rowsBy = (dd: number): void => {
    const at = rows.findIndex((r) => r.part === pointed);
    const r = rows[Math.max(0, Math.min(rows.length - 1, at + dd))];
    if (!r) return;
    focusRow(root.current, r.part);
    point(r.part);
  };
  /* a key that does nothing here lets the browser do what it does (false) */
  const right = (e: KeyboardEvent): undefined => {
    if (e.shiftKey) chapter(1);
    else stepBy(1);
  };
  const left = (e: KeyboardEvent): undefined => {
    if (e.shiftKey) chapter(-1);
    else stepBy(-1);
  };
  const rowKey = (dd: number) => (): false | undefined => {
    if (sc.k !== 'final') return false;
    rowsBy(dd);
    return undefined;
  };
  const end = (k: number) => (): false | undefined => {
    if (sc.k === 'hub') return false;
    go(H.step(k));
    return undefined;
  };
  const turnKey = (): undefined => {
    mv.turn();
  };
  useKeys([
    ['ArrowRight', right],
    ['ArrowLeft', left],
    ['ArrowDown', rowKey(1)],
    ['ArrowUp', rowKey(-1)],
    ['Home', end(0)],
    ['End', end(S.LAST)],
    ['f', turnKey],
  ]);

  const chs = chapters(S, c, sc.i, H);
  const activeCount = chs.reduce((n, ch) => n + ch.steps.filter((s) => !s.nil).length, 0);
  const small = stripParts(S, sc);
  return (
    <div
      className={`page learn ${vars({ '--m': ink(w, c.r) })}`}
      data-mode={sc.k}
      data-step={sc.k === 'hub' ? '' : sc.st.id}
      ref={root}
    >
      <Picker
        name={c.name}
        model={c.model}
        current={sys.id}
        groups={groups(board, (r) => ink(w, r))}
        hrefOf={(id) => H.same(id, mv.side, open)}
        screen={key}
        floor={() => floorOf(navEl.current, strip.current)}
      />
      <div className="learn-main">
        <div className="learn-top">
          {sc.k === 'hub' ? null : <Rail hubTitle={L.title} hub={H.hub()} chapters={chs} at={cur} />}
        </div>
        <div className="learn-head" ref={head}>
          {sc.k === 'hub' ? (
            <HubHead L={L} T={T} start={H.step(0)} count={activeCount} />
          ) : (
            <h1 className="sr">{sc.st.title}</h1>
          )}
        </div>
        <Drawing
          ref={draw}
          c={c}
          st={st}
          places={body?.places ?? []}
          ptag={st?.ptag?.(c) ?? ''}
          still={mv.still || sc.k === 'hub'}
          play={mv.play}
          hidden={sc.k === 'final'}
          D={D}
          NP={M.NP}
          NR={M.NR}
        />
        {sc.k === 'hub' ? <HubBelow ref={below} L={L} T={T} chapters={chs} /> : null}
        {sc.k === 'final' ? (
          <Final
            ref={below}
            side={mv.side}
            rows={rows}
            pointed={pointed}
            hrefOf={(s) => stepHref(s, { prover: sys.id })}
            point={(part) => point(part)}
          />
        ) : null}
        {body ? (
          <StepText
            ref={below}
            body={body}
            open={open}
            onRule={(op) => go(H.same(sys.id, mv.side, op), { replace: true })}
          />
        ) : null}
      </div>
      <aside className="learn-side" aria-label="Prover card preview">
        <div className="learn-cardbox" ref={cardBox}>
          <ProverCard
            ref={card}
            system={sys}
            size="hand"
            open={false}
            side={mv.side}
            show={mv.printed}
            mark={mv.mark}
            onPart={(pp) => point(pp, true)}
            onClick={(e) => {
              const part = printedPartAt(e);
              const to = part ? S.partStep(part) : null;
              if (to && sc.k !== 'final' && !(sc.k === 'step' && sc.st.id === to)) {
                go(stepHref(to, { prover: sys.id }));
                return;
              }
              mv.turn();
            }}
          />
        </div>
        <div className="learn-under">
          <button
            className="btn learn-turn"
            type="button"
            aria-pressed={mv.side === 'back' ? 'true' : 'false'}
            onClick={() => mv.turn()}
          >
            <TurnIcon />
            <span>Flip card</span>
          </button>
          <A className="lnk" href={proverAddr(c.s.id)}>
            {`View ${c.name}`}
          </A>
        </div>
        <StepNav ref={navEl} nav={N} shownAt={mv.shownAt} />
      </aside>
      <Strip
        ref={strip}
        sys={sys}
        hidden={sc.k === 'hub'}
        band={small.includes('proving')}
        chip={small.includes('standing')}
        slot={st?.part ? slot(w, c, st.part) : null}
        toCard={() => {
          if (cardBox.current) scrollTo(cardBox.current, true);
        }}
      />
    </div>
  );
}
