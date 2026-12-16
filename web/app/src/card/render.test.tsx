/* Every card the data holds, drawn on the server: no style attribute (the page's policy forbids one), the parts it
   names are the parts list's, and the label says what the side up says. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { board } from '../app/board';
import { IP } from '../data/ip';
import { Note } from '../data/note';
import { View } from '../data/view';
import { widened } from '../lib/measure';
import { Card } from './Card';
import { CardWorld } from './context';
import { everyCard, itemsOf } from './every';
import { parts, standing, world } from './model';
import type { CardProps } from './props';

const dir = path.resolve(__dirname, '..', '..', 'data');
const read = (n: string): unknown => JSON.parse(readFileSync(path.join(dir, `${n}.json`), 'utf8'));
const ip = IP.parse(read('ip'));
const W = world({ ip, view: View.parse(read('view')), note: Note.parse(read('note')) });
const B = board(ip);
const cards = everyCard(itemsOf(B));
const draw = (props: CardProps, w = W): string =>
  renderToString(
    <CardWorld value={w}>
      <Card {...props} />
    </CardWorld>,
  );

describe('a card drawn on the server', () => {
  for (const c of cards)
    it(c.name, () => {
      const html = draw(c.props);
      expect(html).not.toMatch(/\sstyle=/);
      /* the parts printed on each face are the parts list, in the order of the print */
      const faceOf = (cls: string): string[] => {
        const at = html.indexOf(`ipc-face ${cls}`);
        if (at < 0) return [];
        const next = cls === 'ipc-front' ? html.indexOf('ipc-face ipc-back') : -1;
        const body = html.slice(at, next < 0 ? undefined : next);
        return [...body.matchAll(/data-part="([^"]+)"/g)].map((m) => m[1] ?? '');
      };
      const p = parts(W, c.props, c.props.size ?? 'table');
      expect(faceOf('ipc-front')).toEqual(p.front);
      expect(faceOf('ipc-back')).toEqual(p.back);
      /* the same markup every time: what the server writes is what the browser hydrates */
      expect(draw(c.props)).toBe(html);
    });
  it('every card keeps its words and line breaks where a canvas sets the type a little wider', () => {
    const plain = (html: string): string => html.replace(/ class="[^"]*"/g, '');
    const all = (w: typeof W): string[] => cards.map((c) => plain(draw(c.props, w)));
    const wide = widened(() => all(world({ ip, view: View.parse(read('view')), note: Note.parse(read('note')) })));
    expect(wide).toEqual(all(W));
  });
  it('prints only the parts shown, and marks one', () => {
    const fp = B.systems[0];
    if (!fp) throw new Error('no prover');
    const html = draw({ kind: 'prover', data: fp, size: 'hand', side: 'front', show: ['proving'], mark: 'proving' });
    expect(html).toMatch(/class="ipc-field[^"]* is-marked" data-part="proving"/);
    expect(html).toMatch(/class="ipc-foot is-unprinted" data-part="imprint"/);
    expect(html).toMatch(/class="ipc-key" aria-hidden="true"/);
    expect(html).toMatch(/class="ipc ipc-prover v\w+ has-mark"/);
  });
  it('marks no part on the side turned away', () => {
    const fp = B.systems[0];
    if (!fp) throw new Error('no prover');
    const html = draw({ kind: 'prover', data: fp, size: 'hand', side: 'front', mark: 'one-time' });
    expect(html).not.toMatch(/is-marked|ipc-key|has-mark/);
  });
  it('names its control by the name it prints, and describes it by what the side up says', () => {
    const fp = B.systems[0];
    if (!fp) throw new Error('no prover');
    const html = draw({ kind: 'prover', data: fp, size: 'table' });
    const hit = html.match(/<button type="button" class="ipc-hit" aria-label="([^"]*)" aria-describedby="([^"]+)"/);
    expect(hit?.[1]).toBe('FlashProve');
    expect(html).toContain(
      `id="${hit?.[2]}">FlashProve on Llama 4 Maverick. Passed, 6 of 6 checks passed. Proving one reply costs 40.85× plain serving. Published by Anthropic.</span>`,
    );
    /* the print is seen, not read: the sentence says it */
    expect(html).toMatch(/^<span class="ipc [^>]*><span class="ipc-tilt" aria-hidden="true">/);
  });
  it('prints no standing on a passed front, and the chip and what is missing on one not passed', () => {
    const fp = B.systems[0];
    if (!fp) throw new Error('no prover');
    /* the front alone: the markup holds both faces */
    const front = (html: string): string => html.slice(html.indexOf('ipc-front'), html.indexOf('ipc-back'));
    const passed = front(draw({ kind: 'prover', data: fp, size: 'hand' }));
    expect(passed).toMatch(/data-part="standing"[^>]*><\/span>/);
    expect(passed).not.toContain(fp.standing);
    const held = fp.checks.map((c, i) => (i === 1 ? { ...c, state: 'undecided' as const, cause: 'not run' } : c));
    const open = { ...fp, passed: false, position: null, standing: 'Not passed yet', checks: held };
    const notPassed = front(draw({ kind: 'prover', data: open, size: 'hand' }));
    expect(notPassed).toMatch(/data-part="standing"[^>]*><span[^>]*>Not passed yet<\/span>/);
    expect(notPassed).toContain(`>${standing(W, open).forms[0]}<`);
  });
});
