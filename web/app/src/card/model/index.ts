/* The card's reading of the record: every word, figure and size a card prints, as pure functions of the data. Nothing
   here touches the DOM; the widths are lib/measure.ts's, so the server and the browser set a card alike. */
export { figSize, fitTwo, leadSize, miniWide, nameSize, nilSize, smallName } from './fit';
export { cardName, label } from './label';
export { notRunBack, notRunFront, pileFront } from './notrun';
export { check, criterion, markOf, nested, partSide, parts, printed } from './parts';
export { proverBack, proverFront } from './prover';
export {
  ASKS,
  ask,
  COPIES,
  type Copy,
  causeOf,
  checkInk,
  checkName,
  copies,
  edition,
  gradeInk,
  INKS,
  ink,
  NIL,
  reading,
  rungOf,
  shortModel,
  val,
  withAsks,
} from './read';
export { modelBack, modelFront } from './rung';
export { small } from './small';
export { checkWords, type Standing, standing } from './standing';
export { smallTitle, title } from './title';
export * from './types';
export { world } from './world';
