/* data/view.json: the view the site's pages are drawn from, whole (iproofs.site.view). The schema names what the cards
   read of it; what it does not name is dropped when the file is read. */
import { z } from 'zod/mini';
import { viewFigure, viewGlyph, viewPin, viewRow, viewRowFidelity, viewRung, viewSystem, viewTop } from './prover';

export const View = z.object({
  repository: z.string(),
  link_ref: z.string(),
  licence: z.string(),
  /* Who runs it (views/rules/Partners.tsx): the partners, each with its mark */
  credit: z.object({
    members: z.array(z.object({ name: z.string(), url: z.string(), mark: z.optional(z.nullable(z.string())) })),
  }),
  /* the card (src/card): whether a criterion's grade rests on our reading of the publisher's words */
  rungs: z.array(
    z.object({
      id: z.string(),
      rows: z.array(
        z.object({
          system: z.string(),
          glyph: z.array(z.object({ id: z.string(), reading: z.optional(z.nullable(z.boolean())), ...viewGlyph })),
          /* Rules (views/rules): a figure the rule defines beside the card's, its scope, its value or its reason */
          figures: z.optional(
            z.record(
              z.string(),
              z.object({
                scope: z.optional(z.nullable(z.string())),
                value: z.optional(z.nullable(z.number())),
                null_reason: z.optional(z.nullable(z.string())),
                /* a prover's page (data/prover.ts) */
                ...viewFigure,
              }),
            ),
          ),
          /* the row's FIDELITY test against the bar, on top-token agreement */
          fidelity: z.optional(z.nullable(z.object(viewRowFidelity))),
          /* a prover's page (data/prover.ts) */
          ...viewRow,
        }),
      ),
      /* a prover's page (data/prover.ts) */
      ...viewRung,
    }),
  ),
  /* the card: the line on a changed pin, and who publishes the system (an organisation's name and mark, a person's
     GitHub account) */
  systems: z.record(
    z.string(),
    z.object({
      publisher: z.optional(
        z.nullable(
          z.object({
            name: z.string(),
            kind: z.enum(['organisation', 'person']),
            handle: z.optional(z.nullable(z.string())),
            mark: z.optional(z.nullable(z.string())),
          }),
        ),
      ),
      pin: z.optional(
        z.nullable(
          z.object({
            pull: z.nullable(z.number()),
            by_owner: z.optional(z.nullable(z.boolean())),
            merged: z.optional(z.nullable(z.boolean())),
            ...viewPin,
          }),
        ),
      ),
      ...viewSystem,
    }),
  ),
  /* Learn (views/learn): its title and lead, the articles by track (each with its text in the site's markup), the
     glossary's title, summary and text (### a term). The home (views/provers) reads the lead too: the site's own
     opening, as the Learn hub prints it. About, the glossary and Autoresearch (views/rules/source.ts) read About's
     words, the glossary's and Autoresearch's article and mock-up, all in the Learn pages' Markdown */
  learn: z.object({
    title: z.string(),
    lead: z.string(),
    tracks: z.array(
      z.object({
        name: z.string(),
        pages: z.array(
          z.object({ slug: z.string(), title: z.string(), summary: z.string(), path: z.string(), text: z.string() }),
        ),
      }),
    ),
    glossary: z.object({ title: z.string(), summary: z.string(), text: z.string() }),
    autoresearch: z.object({
      title: z.string(),
      summary: z.string(),
      soon: z.string(),
      text: z.string(),
      mock: z.object({
        label: z.string(),
        app: z.string(),
        path: z.string(),
        note: z.string(),
        heads: z.array(z.string()),
        statement: z.string(),
        theorem: z.string(),
        facts: z.array(z.tuple([z.string(), z.string()])),
        loop: z.object({
          /* the columns: the try's number, its variant and verdict, three figures, whether it was kept */
          head: z.array(z.string()),
          /* what an accepted try's figure says to a screen reader */
          nil: z.string(),
          /* the tries before the table's rows, oldest first: a accepted, r rejected */
          earlier: z.string(),
          /* the table's rows, oldest first: a variant, its verdict and, for the one kept, 'kept' */
          rows: z.array(
            z.union([
              z.tuple([z.string(), z.enum(['accepted', 'rejected'])]),
              z.tuple([z.string(), z.literal('accepted'), z.literal('kept')]),
            ]),
          ),
          /* the try still running: its variant and its verdict */
          running: z.tuple([z.string(), z.string()]),
        }),
      }),
    }),
    about: z.object({
      title: z.string(),
      belief: z.string(),
      parts: z.array(
        z.object({
          id: z.string(),
          title: z.string(),
          rows: z.array(
            z.object({
              k: z.string(),
              id: z.nullable(z.string()),
              src: z.array(z.object({ label: z.string(), href: z.string() })),
              text: z.nullable(z.string()),
              list: z.nullable(z.array(z.string())),
            }),
          ),
        }),
      ),
    }),
  }),
  /* the card: the cited fact of a system not run, and where it is */
  not_run: z.array(
    z.object({
      id: z.string(),
      source: z.optional(
        z.nullable(z.object({ words: z.optional(z.nullable(z.string())), url: z.optional(z.nullable(z.string())) })),
      ),
    }),
  ),
  /* a prover's page (data/prover.ts) */
  ...viewTop,
});
export type View = z.infer<typeof View>;
