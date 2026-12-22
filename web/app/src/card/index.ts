/* The card: the component, its world, its flight, and the pure reading of the record every view shares. */
export { Card } from './Card';
export { CardWorld, useCardWorld } from './context';
export { controlOf, focusCard, partClicked } from './control';
export { flight } from './flight';
export type { CardHandle } from './handle';
export {
  ask,
  copies,
  criterion as criterionPart,
  type Item,
  ink,
  partSide,
  parts,
  reading,
  type Side,
  type Size,
  type Standing,
  standing,
  type World,
  world,
} from './model';
export { replacedBy } from './model/prover';
export type { CardOptions, CardProps, FullCardOptions } from './props';
