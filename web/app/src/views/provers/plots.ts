/* On two axes: the drawing of the plots, as pure functions of the board, the two measures and the plots' geometry (the
   width of the plane and of each plot, the window's height, the width of the labels of the scale, the size of each
   mark's name). One column a model; a prover is a mark at its value, with its small card; provers that stand on each
   other are one mark that says how many it is. Positions are in px from a plot's top left corner, to 0.1 px. */
import type { Board, BoardSystem } from '../../app/board';
import { standing } from '../../card';
import { shortModel } from '../../card/model';
import type { Rung } from '../../data/ip';
import type { Measure, YMeasure } from './def';
import { MEAS, type MeasureDef, type Scale, SIZE_NAME, scaleOf } from './measures';
import { clamp } from './model';

/* the room over the highest value of a plot */
const PAD = 30;
const tenth = (n: number): number => Math.round(n * 10) / 10;

/* the geometry of the plots */
export type Frame = {
  /* plots one under the other (a phone, or a column under 300 px) */
  ph: boolean;
  /* the height of a plot */
  Hh: number;
  /* the column of the scale's labels, at the left of each plot */
  G: number;
  /* the width of each plot */
  W: number[];
  /* the reader's text size, in rem of 16 px */
  rem: number;
};
/* what the page measures (or the prerender assumes) for a frame */
export type FrameInput = {
  phone: boolean;
  plane: number;
  innerHeight: number;
  label: number;
  W: number[];
  rem: number;
};
export const sameFrame = (a: Frame, b: Frame): boolean =>
  a.ph === b.ph &&
  a.Hh === b.Hh &&
  a.G === b.G &&
  a.rem === b.rem &&
  a.W.length === b.W.length &&
  a.W.every((w, i) => w === b.W[i]);

export const nameOf = (k: Measure): string => (k === 'size' ? SIZE_NAME : MEAS[k].name);

/* the frame from the page's measures: the plane's width, the window's height, the widest label of the scale */
export function frameOf(b: Board, x: Measure, y: YMeasure, o: FrameInput): Frame {
  const mY = MEAS[y];
  const mX = x === 'size' ? null : MEAS[x];
  const n = b.rungs.length;
  const ph = o.phone || (o.plane - (n - 1) * 24) / n < 300;
  const most = Math.max(
    1,
    ...b.rungs.map((r) => r.systems.filter((s) => mY.get(s) != null && (!mX || mX.get(s) != null)).length),
  );
  const Hh = ph ? clamp(260, 80 + Math.min(most, 8) * 88, 640) : clamp(320, o.innerHeight - (mX ? 468 : 432), 660);
  const G = Math.max(ph ? 62 : 68, Math.ceil(Math.max(0, o.label)) + (ph ? 8 : 12));
  return { ph, Hh, G, W: o.W, rem: o.rem };
}
/* the height of a plot when the plots stand one under the other: the board's alone */
export const stackedHeight = (b: Board, x: Measure, y: YMeasure): number =>
  frameOf(b, x, y, { phone: true, plane: 0, innerHeight: 0, label: 0, W: [], rem: 1 }).Hh;

export type Scales = { sy: Scale; sx: Scale | null; mY: MeasureDef; mX: MeasureDef | null };
export function scales(b: Board, x: Measure, y: YMeasure): Scales {
  const mY = MEAS[y];
  const mX = x === 'size' ? null : MEAS[x];
  const vals = (m: MeasureDef): number[] => b.systems.map(m.get).filter((v): v is number => v != null);
  return { sy: scaleOf(mY, vals(mY)), sx: mX ? scaleOf(mX, vals(mX), true) : null, mY, mX };
}
export const yAt = (f: Frame, at: number): number => tenth(PAD + (1 - at) * (f.Hh - PAD));

/* ---------- the marks of a column ---------- */
type On = { s: BoardSystem; x: number; y: number; px: number; py: number };
export type Guide = { px: number; py: number; xt: string; yt: string };
export type Passed = 'all' | 'some' | 'none';
export type Mark = {
  /* the mark's key: its prover, or the first of its group */
  key: string;
  px: number;
  py: number;
  /* the lowest value it stands for */
  v: number;
  label: string;
  /* the value printed beside the card (by model), or the span of a group's values */
  text: string[];
  passed: Passed;
  guide: Guide;
} & (
  | { kind: 'one'; on: On }
  /* several at one place, passed first */
  | { kind: 'group'; list: On[] }
);
export type XTick = { x: number; t: string; at: 'start' | 'mid' | 'end' };
export type Column = {
  r: Rung;
  W: number;
  lineX: number;
  /* the values of the scale across that are printed, and the lines of the panel (by value) */
  xts: XTick[];
  gx: { x: number; t: string }[];
  marks: Mark[];
  crowd: boolean;
  /* the provers with a value missing, by what is missing */
  out: { k: string; list: BoardSystem[] }[];
  /* no prover has the two values, or no prover was run at all */
  void: boolean;
  none: boolean;
};

/* by model, the marks stand on one line: in the middle when small cards fit on both sides of it, else to the left */
function lineXOf(f: Frame, W: number): number {
  const G = f.G;
  if (f.ph) return G + 14;
  if (W >= G + 440) return G + 220;
  return Math.round(G + (W - G) * 0.4);
}

/* across a panel the scale runs from its left edge to its right edge: the first value starts at one, the last ends at
   the other, and a value between them is printed where it touches neither its neighbour nor the last */
function across(sx: Scale, f: Frame, W: number): { xts: XTick[]; gx: Column['gx'] } {
  const G = f.G;
  const last = sx.ticks.length - 1;
  const wide = (s: string): number => s.length * 7.4 * f.rem + 14;
  const lastWide = wide(sx.ticks[last]?.t ?? '');
  const xts: XTick[] = [];
  const gx: Column['gx'] = [];
  let free = -1e9;
  sx.ticks.forEach((t, ti) => {
    const x = tenth(G + t.at * (W - G));
    const wd = wide(t.t);
    let at: XTick['at'] = 'mid';
    if (ti === 0) at = 'start';
    else if (ti === last) at = 'end';
    const from = { start: x, mid: x - wd / 2, end: x - wd }[at];
    gx.push({ x, t: t.t });
    if (at !== 'end' && (from < free || from + wd > W - lastWide)) return;
    free = from + wd;
    xts.push({ x, t: t.t, at });
  });
  return { xts, gx };
}

function passedOf(n: number, k: number): Passed {
  if (n === k) return 'all';
  return n ? 'some' : 'none';
}
const PASSED_WORDS: Record<Passed, (n: number) => string> = {
  all: () => ', Passed',
  some: (n) => `, ${n} Passed`,
  none: () => ', Not passed yet',
};

/* marks that stand on each other are one mark that says how many it is; in a column of more than twelve, so are marks
   within 10 px, and groups that touch merge */
function groupsOf(on: On[], crowd: boolean): On[][] {
  const near = crowd ? 10 : 2.5;
  const groups: { px: number; py: number; list: On[] }[] = [];
  for (const m of on.slice().sort((a, c) => a.py - c.py || a.px - c.px)) {
    const g = groups.find((x) => Math.abs(x.py - m.py) <= near && Math.abs(x.px - m.px) <= near);
    if (g) g.list.push(m);
    else groups.push({ px: m.px, py: m.py, list: [m] });
  }
  const mid = (l: On[], get: (m: On) => number): number => l.reduce((s, m) => s + get(m), 0) / l.length;
  const touch = (a: On[], c: On[]): boolean => {
    if (a.length < 2 && c.length < 2) return false;
    const reach = (a.length > 1 ? 11 : 5) + (c.length > 1 ? 11 : 5) + 2;
    return (
      Math.abs(mid(a, (m) => m.py) - mid(c, (m) => m.py)) < reach &&
      Math.abs(mid(a, (m) => m.px) - mid(c, (m) => m.px)) < reach
    );
  };
  const lists = groups.map((g) => g.list);
  for (let merged = crowd; merged; ) {
    merged = false;
    for (let i = 0; i < lists.length && !merged; i++)
      for (let j = i + 1; j < lists.length && !merged; j++) {
        const a = lists[i];
        const c = lists[j];
        if (a && c && touch(a, c)) {
          a.push(...c);
          lists.splice(j, 1);
          merged = true;
        }
      }
  }
  return lists;
}

export function column(b: Board, r: Rung, i: number, f: Frame, sc: Scales): Column {
  const { sy, sx, mY, mX } = sc;
  const W = f.W[i] ?? f.W[0] ?? 0;
  const lineX = lineXOf(f, W);
  const xOf = (v: number): number => (sx ? tenth(f.G + sx.pos(v) * (W - f.G)) : lineX);
  const yOf = (v: number): number => yAt(f, sy.pos(v));
  const { xts, gx } = sx ? across(sx, f, W) : { xts: [], gx: [] };
  const sys = r.systems.map((s) => b.system(s.id)).filter((s): s is BoardSystem => !!s);
  const base = { r, W, lineX, xts, gx };
  if (!sys.length) return { ...base, crowd: false, marks: [], out: [], void: true, none: true };
  const on: On[] = [];
  const outs = new Map<string, BoardSystem[]>();
  for (const s of sys) {
    const y = mY.get(s);
    const x = mX ? mX.get(s) : 0;
    if (y != null && x != null) {
      on.push({ s, x, y, px: xOf(x), py: yOf(y) });
      continue;
    }
    const k = [x == null && mX ? mX.name : '', y == null ? mY.name : ''].filter(Boolean).join(' and ');
    outs.set(k, [...(outs.get(k) ?? []), s]);
  }
  const crowd = on.length > 12;
  const model = shortModel(r.model);
  const marks = groupsOf(on, crowd).map((g): Mark => {
    const m = g[0];
    if (g.length === 1 && m) {
      const s = m.s;
      const text = mY.fmt(m.y);
      const xt = mX ? mX.fmt(m.x) : '';
      return {
        kind: 'one',
        on: m,
        key: s.id,
        px: m.px,
        py: m.py,
        v: m.y,
        label: `${s.name} on ${model}, ${standing(s).word}. ${mY.name}: ${text}${mX ? `. ${mX.name}: ${xt}` : ''}`,
        text: [text],
        passed: s.passed ? 'all' : 'none',
        guide: { px: m.px, py: m.py, xt, yt: text },
      };
    }
    /* several provers at one place: a square with their number, one line in place of their names, and their small cards
       one gesture down */
    const list = g
      .slice()
      .sort((a, c) => Number(c.s.passed) - Number(a.s.passed) || (a.s.position || 1e9) - (c.s.position || 1e9));
    const k = list.length;
    const n = list.filter((x) => x.s.passed).length;
    const px = tenth(list.reduce((a, x) => a + x.px, 0) / k);
    const py = tenth(list.reduce((a, x) => a + x.py, 0) / k);
    const span = (fm: (v: number) => string, get: (x: On) => number): string[] => {
      const vs = list.map(get);
      const lo = fm(Math.min(...vs));
      const hi = fm(Math.max(...vs));
      return lo === hi ? [lo] : [lo, hi];
    };
    const ys = span(mY.fmt, (x) => x.y);
    const xs = mX ? span(mX.fmt, (x) => x.x) : [];
    const passed = passedOf(n, k);
    return {
      kind: 'group',
      list,
      key: list[0]?.s.id ?? '',
      px,
      py,
      v: Math.min(...list.map((x) => x.y)),
      label: `${k} provers on ${model}${PASSED_WORDS[passed](n)}. ${mY.name}: ${ys.join(' to ')}${mX ? `. ${mX.name}: ${xs.join(' to ')}` : ''}`,
      text: ys,
      passed,
      guide: { px, py, xt: xs.join(' to '), yt: ys.join(' to ') },
    };
  });
  return {
    ...base,
    crowd,
    marks,
    out: [...outs].map(([k, list]) => ({ k, list })),
    void: !on.length,
    none: false,
  };
}
