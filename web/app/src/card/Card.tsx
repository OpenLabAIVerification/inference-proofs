/* The card of the site: it prints a prover, a model, a system not run or a pile, at one of four sizes, front or back.
   Its control is a button laid over the whole card, named by the name the card prints and described by the sentence
   of what the side up says (./control.ts); the print is seen, and that sentence is what assistive technology reads.
   Everything it prints is read from its record and the world above it (<CardWorld value={world(...)}>); what it does
   once drawn runs in its hooks (./motion): the turn when `side` changes, the roll of a numeral and the
   change of ink when the record changes, the foil over the part named by `mark`, the wipe of a part that `show`
   prints again, the answer to the pointer and the part under it (`onPart`). */
import { type ReactNode, useId, useImperativeHandle, useRef } from 'react';
import { assertNever } from '../lib/assert';
import { cx } from '../lib/cx';
import { vars } from '../lib/vars';
import { useCardWorld } from './context';
import { focusCard } from './control';
import { Foil } from './Foil';
import { Face } from './faces/Face';
import type { Print } from './faces/Part';
import { PileFront } from './faces/PileFront';
import { SmallPrint } from './faces/Small';
import { cardName, type Item, ink, label, rungOf, type Side, small, smallTitle, title, type World } from './model';
import { useAnswer, useMotion } from './motion/hooks';
import { partEl, useRecordChange } from './motion/print';
import type { Flags } from './motion/registry';
import { type CardProps, type Sheet, sheetOf } from './props';

/* the light on a face: the room's shade, the dim of a turn, the lamp's glint */
function Lights() {
  return (
    <>
      <span className="ipc-shade" />
      <span className="ipc-dim" />
      <span className="ipc-glint" />
    </>
  );
}
/* the stock between the two faces of a card printed on both sides */
function Slabs() {
  return [-0.5, 0, 0.5].map((z) => <span key={z} className={cx('ipc-slab', vars({ '--z': z }))} />);
}
/* the cards under a pile: their angle and their offset in the card's unit */
const UNDER = [
  { a: -2.4, x: 1.8, y: 1.7 },
  { a: 1.9, x: 1.3, y: 1 },
  { a: -1, x: 0.6, y: 0.5 },
] as const;
function Under() {
  return UNDER.map((u) => (
    <span key={u.a} className={cx('ipc-under', vars({ '--ua': u.a, '--ux': u.x, '--uy': u.y }))} />
  ));
}

/* the layers every card is drawn in: it leans (tilt), comes off the table (heave) and turns (turn). What they print is
   seen, not read: the control's description says it */
function Layers({ children }: { children: ReactNode }) {
  return (
    <span className="ipc-tilt" aria-hidden="true">
      <span className="ipc-heave">
        <span className="ipc-turn">{children}</span>
      </span>
    </span>
  );
}

function Body({ w, sheet }: { w: World; sheet: Sheet }) {
  switch (sheet.form) {
    case 'small':
      /* flat ink: no light on it */
      return (
        <Layers>
          <span className="ipc-face ipc-front">
            <span className="ipc-print">
              <SmallPrint s={small(w, sheet.item, sheet.size)} size={sheet.size} />
            </span>
          </span>
        </Layers>
      );
    case 'pile':
      return (
        <>
          <Under />
          <Layers>
            <span className="ipc-face ipc-front">
              <span className="ipc-print">
                <PileFront pile={sheet.pile} />
              </span>
              <Lights />
            </span>
          </Layers>
        </>
      );
    case 'sided': {
      const { item, size, keep, mark } = sheet;
      const printOf = (side: Side): Print => ({ w, item, size, side, keep, mark });
      return (
        <Layers>
          <Slabs />
          {(['front', 'back'] as const).map((s) => (
            <span key={s} className={`ipc-face ipc-${s}`}>
              <span className="ipc-print">
                <Face p={printOf(s)} />
                {mark.at === 'part' && mark.side === s ? <Foil key={mark.part} /> : null}
              </span>
              <Lights />
            </span>
          ))}
        </Layers>
      );
    }
    default:
      return assertNever(sheet);
  }
}

const inkOf = (w: World, it: Item): string | null => {
  if (it.kind === 'prover') return ink(w, rungOf(w, it.data));
  return it.kind === 'model' ? ink(w, it.data) : null;
};
const labelOf = (w: World, sheet: Sheet): string => {
  switch (sheet.form) {
    case 'small':
      return small(w, sheet.item, sheet.size).label;
    case 'pile':
      return label(w, { kind: 'pile', data: sheet.pile }, 'front');
    case 'sided':
      return label(w, sheet.item, sheet.side);
    default:
      return assertNever(sheet);
  }
};
/* the figures the print rounds, in full: the control's hover title */
const titleOf = (sheet: Sheet): string | undefined => {
  switch (sheet.form) {
    case 'small':
      return smallTitle(sheet.item);
    case 'pile':
      return undefined;
    case 'sided':
      return title(sheet.item, sheet.side);
    default:
      return assertNever(sheet);
  }
};
/* the card's name: what its control is called */
const nameOf = (sheet: Sheet): string =>
  cardName(sheet.form === 'pile' ? { kind: 'pile', data: sheet.pile } : sheet.item);
const idOf = (it: Item): string | undefined => (it.kind === 'pile' ? undefined : it.data.id || undefined);
const flagClasses = (f: Flags): string =>
  cx(f.lit && 'is-lit', f.raised && 'is-raised', f.turning && 'is-turning', f.flying && 'is-flying');

export function Card(props: CardProps) {
  const w = useCardWorld();
  const {
    kind,
    data,
    size,
    side,
    show,
    mark,
    live = true,
    onPart,
    ref,
    className,
    children,
    tabIndex,
    'data-autofocus': autofocus,
    ...host
  } = props;
  const sheet = sheetOf(w, props, { size, side, show, mark });
  const up: Side = sheet.form === 'sided' ? sheet.side : 'front';
  const color = inkOf(w, props);
  const el = useRef<HTMLSpanElement>(null);
  const said = useId();
  const flags = useMotion(el, sheet.size, up);
  useAnswer(el, live, onPart);
  useRecordChange(el, kind, data, color, sheet.form === 'sided');
  useImperativeHandle(
    ref,
    () => ({
      get el() {
        return el.current;
      },
      focus() {
        focusCard(el.current);
      },
      part(name, anySide = false) {
        return el.current ? partEl(el.current, name, up, anySide) : null;
      },
    }),
    [up],
  );
  const marked = sheet.form === 'sided' && sheet.mark.at === 'part';
  return (
    <span
      ref={el}
      className={cx(
        'ipc',
        `ipc-${kind}`,
        color && vars({ '--m': color }),
        marked && 'has-mark',
        flagClasses(flags),
        className,
      )}
      data-size={sheet.size}
      data-side={up}
      data-id={idOf(props)}
      {...host}
    >
      <Body w={w} sheet={sheet} />
      <button
        type="button"
        className="ipc-hit"
        aria-label={nameOf(sheet)}
        aria-describedby={said}
        title={titleOf(sheet)}
        tabIndex={live ? tabIndex : -1}
        data-autofocus={autofocus}
      />
      <span className="ipc-said" id={said}>
        {labelOf(w, sheet)}
      </span>
      {children}
    </span>
  );
}
