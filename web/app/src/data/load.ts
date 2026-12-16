/* The data boundary. Five data files and the note, each read once and checked against its schema; nothing downstream
   checks again. In the browser a file is fetched from <base>data/; on the server (the prerender) it is read from the
   build's data folder. Every type the app uses of the data is z.infer of a schema here. */
import type { z } from 'zod/mini';
import { IP } from './ip';
import { LearnWords } from './learn';
import { Note } from './note';
import { ProverWords } from './prover';
import { View } from './view';

export type Data = {
  ip: IP;
  view: View;
  prover: ProverWords;
  learn: LearnWords;
  note: Note;
};
export type DataName = keyof Data;
export const NAMES: readonly DataName[] = ['ip', 'view', 'prover', 'learn', 'note'];

function check<T>(name: DataName, schema: z.ZodMiniType<T>, text: string): T {
  const r = schema.safeParse(JSON.parse(text));
  if (!r.success) {
    const first = r.error.issues[0];
    throw new Error(`data/${name}.json: ${first ? `${first.path.join('.')}: ${first.message}` : 'not valid'}`);
  }
  return r.data;
}

const PARSE: { [K in DataName]: (text: string) => Data[K] } = {
  ip: (t) => check('ip', IP, t),
  view: (t) => check('view', View, t),
  prover: (t) => check('prover', ProverWords, t),
  learn: (t) => check('learn', LearnWords, t),
  note: (t) => check('note', Note, t),
};

/* a file's text as its schema reads it; the error names the file and the place in it */
export function parse<K extends DataName>(name: K, text: string): Data[K] {
  return PARSE[name](text);
}

export interface Source {
  get<K extends DataName>(name: K): Promise<Data[K]>;
}

/* in the browser: one fetch a file, kept */
export function fetched(base: string): Source {
  const once = <K extends DataName>(name: K): (() => Promise<Data[K]>) => {
    let p: Promise<Data[K]> | null = null;
    return () => {
      // `no-cache`: always asked of the server, so a copy the browser kept from an earlier build is never shown
      p ??= fetch(`${base}data/${name}.json`, { cache: 'no-cache' })
        .then((r) => {
          if (!r.ok) throw new Error(`data/${name}.json: ${r.status}`);
          return r.text();
        })
        .then((t) => parse(name, t));
      return p;
    };
  };
  const files: { [K in DataName]: () => Promise<Data[K]> } = {
    ip: once('ip'),
    view: once('view'),
    prover: once('prover'),
    learn: once('learn'),
    note: once('note'),
  };
  return { get: (name) => files[name]() };
}

/* already read (the server): every file parsed once */
export function held(files: Data): Source {
  return { get: (name) => Promise.resolve(files[name]) };
}
