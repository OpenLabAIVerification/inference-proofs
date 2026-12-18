import { describe, expect, it } from 'vitest';
import { bytes, dur, fmt, nb, nth, params, pct, plural, sig, splitFig, times, trim, whole } from './format';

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
  it('times', () => {
    expect(times(40.85304350879595)).toBe('40.85×');
    expect(times(null)).toBe('');
  });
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

describe('fmt, the units a card prints', () => {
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

describe('words around a number', () => {
  it('nth', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111].map(nth)).toEqual([
      '1st',
      '2nd',
      '3rd',
      '4th',
      '11th',
      '12th',
      '13th',
      '21st',
      '22nd',
      '23rd',
      '101st',
      '111th',
    ]);
  });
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
