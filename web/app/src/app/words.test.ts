import { describe, expect, it } from 'vitest';
import { retireHtml, words } from './words';

describe('retired words', () => {
  it('changes the names the site no longer uses', () => {
    expect(words('The glyph shows five petals on each system page.')).toBe(
      "The criteria show five criteria on each prover's page.",
    );
    expect(words('At Level 1, every rung has a model.')).toBe('In this benchmark, every model has a model.');
    expect(words('Level 1 is frozen.')).toBe('This benchmark is frozen.');
    expect(words('Contest a row')).toBe('Contest a card');
    expect(words('Open an issue naming the row.')).toBe('Open an issue naming the prover.');
    expect(words('takes 5 s')).toBe('takes 5 s');
  });
  it('leaves code and a link that leaves the site as they are', () => {
    expect(retireHtml('<p>the glyph <code>glyph</code> <a href="x" target="_blank">rung</a> rung</p>')).toBe(
      '<p>the criteria <code>glyph</code> <a href="x" target="_blank">rung</a> model</p>',
    );
    expect(retireHtml('<a href="#/x">rung</a> <br> rung')).toBe('<a href="#/x">model</a> <br> model');
  });
});
