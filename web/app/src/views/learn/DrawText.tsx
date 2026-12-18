/* A text of the request as the drawing sets it: a grid of its measure's columns (the measure is a rule of draw.ts on
   the box's height), its tokens taking their places in reading order, so its lines break where they break at every
   height. A token a check alters carries its mark. */
import { vars } from '../../lib/vars';
import type { Token } from './drawModel';

type Props = { id: 'prompt' | 'reply'; cls: string; toks: readonly Token[] };

export function DrawText({ id, cls, toks }: Props) {
  return (
    <div className={`${cls} learn-txt`} data-it={id}>
      <div className={`learn-on learn-tg learn-tg-${id}`}>
        {toks.map((t) => (
          <i
            key={t.id}
            className={['learn-tok', vars({ '--d': t.delay }), t.miss ? 'is-miss' : '', t.alt >= 0 ? 'has-alt' : '']
              .filter(Boolean)
              .join(' ')}
            data-l={t.len}
            data-br={t.br ? '' : undefined}
          >
            {t.alt >= 0 ? (
              <i className={`learn-alt${id === 'reply' ? ' is-cyc' : ''} ${vars({ '--n': t.alt })}`}>
                <u />
              </i>
            ) : null}
          </i>
        ))}
      </div>
    </div>
  );
}
