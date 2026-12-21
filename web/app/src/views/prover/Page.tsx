/* A prover's page: the card held beside a data sheet of six sections. The page's state is state.ts's (the address it
   stands for, what is open, the side of the card, its landing); where the reader is comes from dom.ts (the section
   read, the rail stuck, the sections seen); a part of the card under the pointer is lit on the page, and pointing at
   the page marks nothing on the card.

   A landing is done once the page has drawn it: an address with a section lands there (the faces in first), another
   prover's page opens at its section or its top, an address of this prover travels to what it names, a gesture writes
   its address. While the page travels, the rail says where to; once it is there, the rail follows the reading again
   and the address follows the rail. Every delay has one owned timer. */
import {
  type MouseEvent,
  useCallback,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { criterion as criterionAddr, prover as proverAddr } from '../../app/addr';
import { useKeys } from '../../app/keys';
import { reveal, scrollTo } from '../../app/motion';
import { go, here } from '../../app/nav';
import { frame, useFrame } from '../../app/store';
import { criterionPart, ink, partClicked, useCardWorld } from '../../card';
import { A } from '../../frame/link';
import { Crumb, Standing } from '../../frame/pieces';
import { assertNever } from '../../lib/assert';
import { cx } from '../../lib/cx';
import { useTimeout } from '../../lib/time';
import { vars } from '../../lib/vars';
import { F, ViewData } from './bits';
import { type Ctx, stepTo } from './ctx';
import { isSection, type ProverParams, type Section } from './def';
import { atTop, focusHeading, landing, useHeight, useLines, useReading, useSeen, useStuck, whenFacesIn } from './dom';
import { FoldsData } from './Fold';
import { Held } from './Held';
import { partOn } from './pointing';
import { RailData } from './Rail';
import { LitData, SeenData } from './Sec';
import { Sheet } from './Sheet';
import { stripOf } from './standing';
import {
  ARRIVED,
  addrOf,
  again,
  arrive,
  follows,
  initial,
  keptSection,
  LANDED,
  type Landing,
  type Rail,
  railAt,
  railMove,
  read,
  type Target,
  toggleCrit,
  toggleFold,
  turn,
  written,
} from './state';

export function Page({ p, c }: { p: ProverParams; c: Ctx }) {
  const { s, b } = c;
  const w = useCardWorld();
  const root = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLElement>(null);
  const rail = useRef<HTMLDivElement>(null);
  const acts = useRef<HTMLDivElement>(null);

  /* ---------- the page's state: an address handed over, or a link to the one shown, is met in the same draw ---------- */
  const how = useFrame((x) => x.how);
  const still = useFrame((x) => x.still);
  const same = useFrame((x) => x.same);
  const [held, setSt] = useState(() => initial(p, same));
  const st = again(arrive(held, p, { pop: how.kind === 'pop', still }), same);
  if (st !== held) setSt(st);
  /* the page writes the address it stands for: a change on the same screen is no step of the history */
  const write = (params: ProverParams): void => {
    const a = addrOf(params);
    if (a === here()) return;
    setSt((x) => written(x, a));
    go(a, { replace: true });
  };

  /* ---------- where the reader is ---------- */
  const [railSt, setRail] = useState<Rail>({ kind: 'address' });
  const ln = useLines(root, rail);
  const reading = useReading(sheet, ln, s.id, (now, byReader) => {
    if (railSt.kind !== 'reading') return;
    if (!byReader) {
      if (railSt.glide) setRail(LANDED);
      return;
    }
    if (!railSt.glide || railSt.follow) setRail({ kind: 'reading', glide: true, follow: false });
    if (!frame().finder.open) setSt((x) => (follows(x.params, now) ? read(x, now) : x));
  });
  const at = railAt(railSt, reading, st.params);
  const seen = useSeen(sheet, s.id);
  const stuck = useStuck(head, rail, ln, s.id);
  const actsH = useHeight(acts);
  const [hover, setHover] = useState<string | null>(null);
  /* the part of the card under the pointer, kept only when a click on it leads somewhere on the page: the card lays a
     foil over it and the page lights it */
  const onPart = useCallback((part: string | null): void => {
    setHover(part && sheet.current && partOn(sheet.current, part) ? part : null);
  }, []);
  const [flash, setFlash] = useState<string | null>(null);
  const flashing = useTimeout();
  const arrival = useTimeout();

  /* the page travels to a place: a section with its own air under the rail, an item 20 px under it. Returns the time
     the move takes, in ms. */
  const travel = (t: Target, smooth: boolean): number => {
    const r = root.current;
    const sh = sheet.current;
    const rl = rail.current;
    if (!r || !sh || !rl) return 0;
    if (t.section) seen.see(t.section);
    setRail({ kind: 'travel', to: t.section ?? at, glide: smooth });
    const took = scrollTo(landing(r, sh, rl, t), smooth);
    if (!took) stuck.settle();
    arrival.start(() => setRail(ARRIVED), took + 40);
    return took;
  };
  /* once a travel has ended, the address follows the section read (from the state as it stands then: a reading heard
     meanwhile is not undone) */
  const follow = useEffectEvent(() => {
    if (reading !== undefined && !frame().finder.open)
      setSt((x) => (follows(x.params, reading) ? read(x, reading) : x));
  });
  useEffect(() => {
    if (railSt.kind === 'reading' && railSt.follow) follow();
  }, [railSt]);

  /* ---------- the landing of what the page has drawn ---------- */
  const perform = useEffectEvent((l: Landing): (() => void) | undefined => {
    switch (l.kind) {
      case 'stay':
        return undefined;
      case 'write':
        write(st.params);
        return undefined;
      case 'first':
        return whenFacesIn(() => {
          if (l.to.section && frame().how.y == null && atTop()) travel(l.to, false);
          else setRail((r) => (r.kind === 'address' ? LANDED : r));
        });
      case 'prover':
        if (frame().how.y != null) return undefined;
        if (l.to.section) travel(l.to, false);
        else if (at != null) scrollTo(0);
        return undefined;
      case 'move': {
        /* the address is written again once the router has done with this one */
        let live = true;
        if (l.write)
          queueMicrotask(() => {
            if (live) write(st.params);
          });
        if (l.to && frame().how.y == null) travel(l.to, l.smooth);
        return () => {
          live = false;
        };
      }
      default:
        return assertNever(l);
    }
  });
  useLayoutEffect(() => perform(st.landing), [st.landing]);

  /* the head arrives with another prover, and on a page drawn by a move (not the one the server drew, not one put
     back as it was) */
  const shown = useRef<string | null>(null);
  useLayoutEffect(() => {
    const before = shown.current;
    if (before === s.id) return;
    shown.current = s.id;
    const f = frame();
    if (!f.still && f.how.kind !== 'first')
      reveal(head.current?.children, before ? { stagger: 30, y: 8 } : { stagger: 40, y: 10 });
  }, [s.id]);

  /* ---------- the reader's gestures ---------- */
  const onCrit = useCallback((slug: string, open: boolean) => {
    const still = frame().still;
    setSt((x) => toggleCrit(x, slug, open, still));
  }, []);
  const onFold = useCallback((k: string, open: boolean) => {
    const [section, item] = k.split('/');
    if (isSection(section) && item) setSt((x) => toggleFold(x, k, open, section, item));
  }, []);
  const onTurn = useCallback(() => setSt(turn), []);
  const onTab = (e: MouseEvent, k: Section): void => {
    if (e.metaKey || e.ctrlKey) return;
    e.preventDefault();
    e.stopPropagation();
    setSt((x) => read(x, k));
    travel({ section: k, item: null }, true);
    focusHeading(k);
  };
  /* a click on a part of the card that is on the page leads there and lights it once there, one on a criterion opens
     it; on plain stock the card turns */
  const onCard = (e: MouseEvent<HTMLElement>): void => {
    const part = partClicked(e)?.dataset['part'] ?? null;
    const cr = s.criteria.find((x) => criterionPart(x) === part);
    if (cr) {
      go(criterionAddr(s.id, cr.name), { replace: true });
      return;
    }
    const to = part && sheet.current ? partOn(sheet.current, part) : null;
    if (!part || !to) {
      onTurn();
      return;
    }
    let took: number;
    if (to.whole) took = travel({ section: to.section, item: null }, true);
    else {
      setRail({ kind: 'travel', to: at, glide: false });
      took = scrollTo(to.el, true, { block: 'center' });
      arrival.start(() => setRail(ARRIVED), took + 40);
    }
    if (to.section) seen.see(to.section);
    flashing.start(() => {
      setFlash(part);
      flashing.start(() => setFlash(null), 900);
    }, took);
  };

  /* ---------- keys: f turns the card; left and right, the next prover on the same model ---------- */
  const step = (d: number): void => {
    const n = stepTo(b, s, d);
    if (n.id !== s.id) go(proverAddr(n.id, keptSection(at)), { replace: true });
  };
  useKeys([
    ['f', () => void onTurn()],
    ['ArrowRight', () => void step(1)],
    ['ArrowLeft', () => void step(-1)],
  ]);
  const openOther = useCallback(
    (id: string, el: HTMLElement) => go(proverAddr(id, keptSection(at)), { from: el }),
    [at],
  );

  /* ---------- the page ---------- */
  const folds = useMemo(() => ({ state: st.folds, toggle: onFold }), [st.folds, onFold]);
  const lit = useMemo(() => ({ hover, flash }), [hover, flash]);
  /* the sheet is drawn again only when what it holds changes: a mark or a part lit reach their pieces by context */
  const sheetEl = useMemo(
    () => <Sheet key={s.id} c={c} crit={st.crit} onCrit={onCrit} openOther={openOther} head={head} rail={rail} />,
    [s.id, c, st.crit, onCrit, openOther],
  );
  const strip = stripOf(c);
  const inked = vars({ '--m': ink(w, s.rungRef), ...(actsH == null ? {} : { '--acts-h': `${actsH}px` }) });
  return (
    <ViewData value={c.view}>
      <div className={cx('page prover', inked, stuck.stuck && 'is-stuck', stuck.quiet && 'is-flat')} ref={root}>
        <Crumb to="/">Provers</Crumb>
        <A className="prover-id" tabIndex={-1} aria-hidden="true" href={proverAddr(s.id)}>
          <b className="d">{s.name}</b>
          <Standing passed={s.passed} standing={s.standing} />
          <span className="prover-id-m inkband d">{strip.model}</span>
          {strip.x == null ? null : <F n={strip.x} u="×" />}
        </A>
        <div className="prover-grid">
          <aside className="prover-held hand-size">
            <Held
              s={s}
              back={st.back}
              mark={hover}
              onPart={onPart}
              onCard={onCard}
              onTurn={onTurn}
              acts={acts}
              any={b.systems.some((x) => x.id !== s.id)}
            />
          </aside>
          <div className={cx('prover-sheet', seen.whole && 'is-whole')} ref={sheet}>
            <FoldsData value={folds}>
              <SeenData value={seen.seen}>
                <LitData value={lit}>
                  <RailData value={{ at, move: railMove(railSt), onTab }}>{sheetEl}</RailData>
                </LitData>
              </SeenData>
            </FoldsData>
          </div>
        </div>
      </div>
    </ViewData>
  );
}
