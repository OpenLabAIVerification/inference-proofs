/* The geometry of the page's drawings: a place in percent of the drawing's own width (a drawing holds at any width with
   its type at its true size), a scale in percent, and a p-value as the site prints it. */

export const pc = (v: number): string => `${Math.round(v * 1e4) / 100}%`;

/* one tick of an axis: its place (0 to 1), its words, and how its words stand on the tick */
export type Tick = { key: number; at: number; words: string | null; anchor: 'start' | 'middle' | 'end' };
const anchorOf = (i: number, last: number): Tick['anchor'] => {
  if (i === 0) return 'start';
  return i === last ? 'end' : 'middle';
};

/* a scale in percent from the tens under the lowest value to 100, one tick every ten */
export type PctScale = { at: (v: number) => number; ticks: Tick[] };
export function pctScale(values: readonly number[]): PctScale {
  const lo = Math.floor(Math.min(...values) / 10) * 10;
  const at = (v: number): number => (v - lo) / (100 - lo);
  const list: number[] = [];
  for (let t = lo; t <= 100; t += 10) list.push(t);
  return {
    at,
    ticks: list.map((t, i) => ({ key: t, at: at(t), words: `${t} %`, anchor: anchorOf(i, list.length - 1) })),
  };
}

/* a p-value as the site prints it: two figures; at the lowest value the test can return it is a bound. Split where the
   exponent is raised, so a caller joins its own words to either side. */
export type PWords = { head: string; sup: string | null; tail: string };
type Test = { method?: string | null | undefined; n?: number | null | undefined } | null | undefined;
/* the lowest p a test can return: one over the resamples and one of a Monte Carlo test, 2^-n of an exact one */
function floorOf(t: Test, resamples: number | null | undefined): number | null {
  if (!t || t.method === 'monte-carlo') return resamples ? 1 / (resamples + 1) : null;
  return t.n ? 2 ** -t.n : null;
}
export function pWords(p: number | null | undefined, t: Test, resamples: number | null | undefined): PWords | null {
  if (p == null) return null;
  const mc = !t || t.method === 'monte-carlo';
  const floor = floorOf(t, resamples);
  const at = floor != null && p <= floor * 1.0000001;
  const e = Math.floor(Math.log10(p));
  const op = at && mc ? '<' : '=';
  const tail = at ? ', the test’s floor' : '';
  return p >= 0.001
    ? { head: `p ${op} ${p.toPrecision(2)}`, sup: null, tail }
    : { head: `p ${op} ${(p / 10 ** e).toFixed(1)} × 10`, sup: `−${-e}`, tail };
}
