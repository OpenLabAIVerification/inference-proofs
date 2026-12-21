import { describe, expect, it } from 'vitest';
import { bytes, cardFmt, dur, fmt, nb, params, pct, plural, sig, splitFig, trim, whole } from './format';

/* every case is the site's printed form of a figure, computed by hand */
describe('sig', () => {
  it('prints four significant figures with grouping', () => {
    expect(sig(40.85304350879595)).toBe('40.85');
    expect(sig(1239.6565338906444)).toBe('1,240');
    expect(sig(24015.31734474674)).toBe('24,020');
    expect(sig(0.19183702853385418)).toBe('0.1918');
    expect(sig(5)).toBe('5.000');
    expect(sig(0)).toBe('0.000');
  });
  it('takes another count of figures', () => {
    expect(sig(18.775626, 3)).toBe('18.8');
    expect(sig(1, 3)).toBe('1.00');
  });
  it('prints nothing for a missing value', () => {
    expect(sig(null)).toBe('');
    expect(sig(undefined)).toBe('');
  });
});

describe('the IP formatters', () => {
  it('bytes', () => {
    expect(bytes(18775626.71111111)).toBe('18.8 MB');
    expect(bytes(3908618263.5333333)).toBe('3.91 GB');
    expect(bytes(999)).toBe('999 B');
    expect(bytes(1000)).toBe('1.00 kB');
    expect(bytes(5e15)).toBe('5,000 TB');
    expect(bytes(null)).toBe('');
  });
  it('dur', () => {
    expect(dur(0.42)).toBe('420 ms');
    expect(dur(17.826308880980555)).toBe('17.8 s');
    expect(dur(150)).toBe('2.50 min');
    expect(dur(4320)).toBe('1.20 h');
    expect(dur(null)).toBe('');
  });
  it('trim', () => {
    expect(trim('8.00')).toBe('8');
    expect(trim('1.50')).toBe('1.5');
    expect(trim('400')).toBe('400');
  });
  it('params', () => {
    expect(params(400000000000)).toBe('400B');
    expect(params(8030261248)).toBe('8.03B');
    expect(params(124439808)).toBe('124M');
    expect(params(17000000000)).toBe('17B');
  });
});

describe('fmt, the units a page prints', () => {
  it('mb', () => expect(fmt.mb(18775626.71111111)).toBe('18.78 MB'));
  it('s', () => {
    expect(fmt.s(17.826308880980555)).toBe('17.83 s');
    expect(fmt.s(987.8363556586668)).toBe('987.8 s');
  });
  it('gpus', () => {
    expect(fmt.gpus(7.837126473291675)).toBe('7.837 GPU-s');
    expect(fmt.gpus(0)).toBe('0 GPU-s');
  });
  it('pct, one decimal', () => {
    expect(fmt.pct(86.40407986111111)).toBe('86.4 %');
    expect(fmt.pct(100)).toBe('100.0 %');
    expect(pct(92.03125)).toBe('92.0 %');
  });
  it('rate: an integer from 10,000', () => {
    expect(fmt.rate(11876.184146671147)).toBe('11,876');
    expect(fmt.rate(2668.932082158714)).toBe('2,669');
    expect(fmt.rate(2.152960928445485)).toBe('2.153');
  });
  it('x', () => expect(fmt.x(1239.6565338906444)).toBe('1,240×'));
});

describe('cardFmt, the figures a card rounds', () => {
  it('two significant figures', () => {
    expect([3.9409495803513552, 4592.951090365997, 24144.642171197916, 66062.92760278194].map(cardFmt.x)).toEqual([
      '3.9×',
      '4,600×',
      '24,000×',
      '66,000×',
    ]);
    expect([22993346.791666668, 1276795, 3908618263.5333333].map(cardFmt.mb)).toEqual(['23 MB', '1.3 MB', '3,900 MB']);
    expect([4.905537594841666, 0.2148976748, 1369.6465010613333].map(cardFmt.s)).toEqual([
      '4.9 s',
      '0.21 s',
      '1,400 s',
    ]);
    expect([0.19183702853385418, 27495.856371023834, 0].map(cardFmt.gpus)).toEqual([
      '0.19 GPU-s',
      '27,000 GPU-s',
      '0 GPU-s',
    ]);
    expect([2668.932082158714, 37086.59629020671].map(cardFmt.rate)).toEqual(['2,700', '37,000']);
  });
  it('a figure that rounds up a digit', () => {
    expect([9.96, 99.6, 0.0996].map(cardFmt.num)).toEqual(['10', '100', '0.10']);
  });
  it('the token match keeps its decimal', () => {
    expect([98.92682926829268, 99.89949748743719].map(cardFmt.pct)).toEqual(['98.9 %', '99.9 %']);
  });
  it('three digits after a separator are thousands from 1 up', () => {
    for (let x = 1; x < 1e7; x *= 1.013) expect(cardFmt.num(x)).toMatch(/^(\d\.\d|\d{2,3}|\d{1,3}(,\d{3})+)$/);
  });
  it('two provers ranked one above the other print different multiples (the 0.9 margin of STANDARD.md §9)', () => {
    for (let x = 0.01; x < 1e7; x *= 1.0007) expect(cardFmt.x(x * 0.9)).not.toBe(cardFmt.x(x));
  });
});

describe('words around a number', () => {
  it('plural', () => {
    expect(plural(1, 'reply')).toBe('1 reply');
    expect(plural(3, 'reply')).toBe('3 replies');
    expect(plural(1, 'check')).toBe('1 check');
    expect(plural(4, 'check')).toBe('4 checks');
  });
  it('nb joins a number to its unit', () => {
    expect(nb('takes 7.837 GPU-s and 18.78 MB')).toBe('takes 7.837 GPU-s and 18.78 MB');
    expect(nb('86.4 % of 512 tokens')).toBe('86.4 % of 512 tokens');
    expect(nb('4 × H200')).toBe('4 × H200');
    expect(nb('<a title="5 s">5 s</a>')).toBe('<a title="5 s">5 s</a>');
    expect(nb(null)).toBe('');
  });
  it('splitFig', () => {
    expect(splitFig('18.78 MB')).toEqual({ num: '18.78', unit: 'MB', times: false });
    expect(splitFig('40.85×')).toEqual({ num: '40.85', unit: '×', times: true });
    expect(splitFig('1,240')).toEqual({ num: '1,240', unit: '', times: false });
  });
  it('whole', () => {
    expect(whole(10000)).toBe('10,000');
    expect(whole(100)).toBe('100');
    expect(whole(1)).toBe('1');
    expect(whole(0.01)).toBe('0.01');
    expect(whole(0.000123456)).toBe('0.000123');
    expect(whole(60)).toBe('60');
  });
});
