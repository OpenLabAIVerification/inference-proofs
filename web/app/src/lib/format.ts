/* How the site prints a number: the one module every screen formats a figure with. One unit a quantity (GPU-s, MB, s,
   %), cost in held GPU-seconds, a measured zero as "0". An integer part is never rounded; decimals fill a page's
   figure to four significant figures (fmt), a card's to one place (cardFmt, STANDARD.md §12). A figure is rounded where it
   is printed: an order or a position reads the stored value. */

/* x with the decimals that n significant figures leave it, its integer part whole, en-US grouping: 3.941, 24,145;
   '' for a missing value */
export function sig(x: number | null | undefined, n = 4): string {
  if (x == null) return '';
  const digits =
    Math.abs(x) >= 10 ** n
      ? { maximumFractionDigits: 0 }
      : { minimumSignificantDigits: n, maximumSignificantDigits: n };
  return Number(x).toLocaleString('en-US', digits);
}

/* bytes in the nearest unit of 1000, three figures: '18.8 MB' */
export function bytes(b: number | null | undefined): string {
  if (b == null) return '';
  const units = ['B', 'kB', 'MB', 'GB', 'TB'];
  let i = 0;
  let v = b;
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000;
    i++;
  }
  return `${sig(v, 3)} ${units[i] ?? ''}`;
}

/* a duration in the nearest unit, three figures: '420 ms', '17.8 s', '2.50 min', '1.20 h' */
export function dur(s: number | null | undefined): string {
  if (s == null) return '';
  if (s < 1) return `${sig(s * 1000, 3)} ms`;
  if (s < 60) return `${sig(s, 3)} s`;
  if (s < 3600) return `${sig(s / 60, 3)} min`;
  return `${sig(s / 3600, 3)} h`;
}

/* trailing zeros of a decimal cut: '8.00' -> '8', '1.50' -> '1.5'; a whole number is left as it is */
export const trim = (t: string): string => (t.includes('.') ? t.replace(/0+$/, '').replace(/\.$/, '') : t);

/* a count of parameters: '400B', '8.03B', '124M' */
export const params = (p: number): string => (p >= 1e9 ? `${trim(sig(p / 1e9, 3))}B` : `${trim(sig(p / 1e6, 3))}M`);

/* a card's figure: one decimal, whole from 1,000 up, two significant figures under 1: 3.9, 40.9, 24,145, 0.19 */
function glance(x: number): string {
  const a = Math.abs(x);
  if (a < 1) return sig(x, 2);
  const places = a >= 999.95 ? 0 : 1;
  return x.toLocaleString('en-US', { minimumFractionDigits: places, maximumFractionDigits: places });
}

/* each quantity in its unit, its number written by `f` */
const units = (f: (x: number) => string) => ({
  /* a multiple's numeral, its sign set apart */
  num: (x: number): string => f(x),
  /* proof size, bytes in MB */
  mb: (b: number): string => `${f(b / 1e6)} MB`,
  /* time to check, seconds */
  s: (s: number): string => `${f(s)} s`,
  /* cost: held GPU-seconds, a reply's and the one-time work's (§4.6) */
  gpus: (s: number): string => `${s === 0 ? '0' : f(s)} GPU-s`,
  /* the share of same tokens, one decimal: 98.9 % and 99.9 % stay distinct */
  pct: (p: number): string => `${Number(p).toFixed(1)} %`,
  /* tokens per GPU-second */
  rate: (x: number): string => f(x),
  /* a multiple */
  x: (x: number): string => `${f(x)}×`,
});

/* a page's figures */
export const fmt = Object.freeze(units((x) => sig(x)));

/* a card's figures: '3.9×', '40.9×', '24,145×', '23.0 MB', '0.19 GPU-s' */
export const cardFmt = Object.freeze(units(glance));

/* the share of same tokens as a figure */
export const pct = fmt.pct;

/* '3 replies', '1 reply', '2 checks' */
export function plural(n: number, w: string): string {
  return `${n} ${w === 'reply' && n !== 1 ? 'replies' : w + (n === 1 || w === 'reply' ? '' : 's')}`;
}

/* a number is not parted from the unit after it, nor a multiplication sign from its two sides: no-break spaces
   Markup may be passed: what stands inside a tag is left as it is. */
const glue = (t: string): string =>
  t.replace(/(\d)\s(?=(?:(?:ms|s|GPU-s|MB|bits?|tokens?|replies|nats)\b|%|×))/g, '$1 ').replace(/\s×\s(?=\S)/g, ' × ');
export function nb(text: string | null | undefined): string {
  const t = String(text ?? '');
  return t.includes('<')
    ? t
        .split(/(<[^>]*>)/)
        .map((p, i) => (i % 2 ? p : glue(p)))
        .join('')
    : glue(t);
}

/* a figure split into its number and its unit, as Fig (frame/pieces.tsx) prints it ('18.78 MB' -> ['18.78', 'MB'];
   '40.85×' -> ['40.85', '×']; 'not measured' -> ['not', 'measured']) */
export function splitFig(text: string): { num: string; unit: string; times: boolean } {
  const i = text.lastIndexOf(' ');
  if (i < 0) {
    const x = /×$/.test(text);
    return { num: text.replace(/×$/, ''), unit: x ? '×' : '', times: x };
  }
  return { num: text.slice(0, i), unit: text.slice(i + 1), times: false };
}

/* a value of a scale's tick, as the axes print it: a whole number with its grouping from 1, three significant figures
   under it ('10,000', '100', '0.01') */
export const whole = (t: number): string =>
  t >= 1 ? Math.round(t).toLocaleString('en-US') : String(Number(Number(t).toPrecision(3)));
