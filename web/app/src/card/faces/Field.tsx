/* The field of a prover's card: the lead figure in its sentence, on the model's ink (bare between two rules of it when
   the prover has not passed). With no figure the quantity is named, the words stand where the numeral would, then
   the cause. `note` travels with the figure, against the right margin of the last line. */

import { cx } from '../../lib/cx';
import { vars } from '../../lib/vars';
import type { PartName } from '../model';
import type { Sentence } from '../model/figure';
import { Roll } from '../Roll';
import { Part, type Print } from './Part';

type Props = { p: Print; part: PartName; k: string; back: boolean; passed: boolean; sentence: Sentence; model: string };

function Words({ p, k, sentence: s }: Pick<Props, 'p' | 'k' | 'sentence'>) {
  if (s.at === 'nil')
    return (
      <>
        <span className={cx('ipc-lead is-nil', vars({ '--ls': s.size }))} data-k={k}>
          {s.words}
        </span>
        <span className={cx('ipc-lab ipc-fitted', vars({ '--cs': s.fit }))}>{s.cause}</span>
      </>
    );
  return (
    <>
      <span className={cx('ipc-lead', vars({ '--ls': s.size }))}>
        <Roll t={s.numeral} />
        <span className="ipc-x">×</span>
      </span>
      <span className="ipc-after">
        <span className="ipc-lab">{s.after}</span>
        {s.note ? (
          <Part p={p} name="replies-per-proof" className="ipc-d ipc-per" k={`${k}-note`}>
            {s.note}
          </Part>
        ) : null}
      </span>
    </>
  );
}

export function Field({ p, part, k, back, passed, sentence, model }: Props) {
  return (
    <Part p={p} name={part} className={cx('ipc-field', back && 'is-b', !passed && 'is-open')}>
      <span className="ipc-lab ipc-field-title">
        <span className="ipc-field-operation">{sentence.at === 'figure' ? sentence.before : sentence.noun}</span>{' '}
        <Part p={p} name="model" className="ipc-field-model" k="on">
          <span className="ipc-field-separator">·&nbsp;</span>
          {model}
        </Part>
      </span>
      <Words p={p} k={k} sentence={sentence} />
    </Part>
  );
}
