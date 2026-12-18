/* The names a prover's page gives what the records hold: a run, its folder, a file of the repository, the kind of a
   check's evidence, a control spelled out, a copy of the model. Words only: the records' own ids go in, the site's
   words come out. */
import type { View } from '../../data/view';
import { cap } from '../../lib/text';

/* "2026-11-11-flashprove-…-hosted-1" is printed "2026-11-11 · 1", as the site does */
export function runName(id: string): string {
  const m = /^(\d{4}-\d\d-\d\d)-.*?-(\d+)$/.exec(String(id));
  return m ? `${m[1]} · ${m[2]}` : String(id);
}
/* the folder of a run a record's path lies in, or null */
export function runDir(path: string): string | null {
  const m = /^(.*\/(\d{4}-\d\d-\d\d-[^/]+))\//.exec(`${path}/`);
  return m?.[2] ?? null;
}
/* a link to a file of the repository at the release's ref */
export const blob = (v: View, path: string): string =>
  `${v.repository}/blob/${v.link_ref || 'main'}/${String(path).replace(/\/$/, '')}`;

/* the record a check's evidence is: its kind */
const EVID: ReadonlyArray<readonly [RegExp, string]> = [
  [/run\.json/, 'run record'],
  [/controls\.json/, 'controls'],
  [/verify-trace/, 'verify traces'],
  [/fidelity\.json/, 'fidelity record'],
];
export const evName = (p: string): string => EVID.find((e) => e[0].test(p))?.[1] ?? 'record';
/* the sixth check is the Fidelity check, as the card's back names it: Fidelity alone is the criterion */
export const checkName = (c: { id: string; name: string }): string => (c.id === 'fidelity' ? 'Fidelity check' : c.name);

/* what a counted trial did, in the site's words; the numbers are the record's */
export const TRIAL: Readonly<Record<string, string>> = {
  P1: 'proving with one modified weight',
  C3: 'checking an honest proof against the modified weights’ commitment',
  C2: 'changing one prompt token',
  'C1:first': 'changing the first reply token',
  'C1:last': 'changing the last reply token',
  'C1:interior': 'changing one interior reply token',
};
/* a control's code spelled out with what its trial does */
export const spell = (t: string): string =>
  t
    .replace(/^C1 at the (first|last|interior) position(?=:)/, (_m, p: string) => `${cap(TRIAL[`C1:${p}`] ?? '')} (C1)`)
    .replace(/^(P1|C2|C3)(?=:)/, (_m, k: string) => `${cap(TRIAL[k] ?? '')} (${k})`);
/* a check's note names runs: each printed as the site prints a run */
export const noteOf = (note: string): string =>
  String(note).replace(/\d{4}-\d\d-\d\d-[\w.-]*?-\d+(?=[:;,]|$)/g, runName);

/* a copy of the model, by its id: a quantized copy by its bits, the others by what they are */
const COPIES: ReadonlyArray<readonly [RegExp, string]> = [
  [/^reference/, 'original model (rerun)'],
  [/^smaller-model$/, 'smaller model'],
  [/^drop-every-4th-block$/, 'every 4th block dropped'],
];
export function copyName(id: string): string {
  const q = /^q(\d+)_/.exec(id);
  if (q) return `${q[1]}-bit copy`;
  return COPIES.find(([re]) => re.test(id))?.[1] ?? id;
}
/* a quantized copy's code ('Q4_K_M'), printed after its name */
export const copyCode = (id: string): string | null => (/^q\d/.test(id) ? id.toUpperCase() : null);
/* the word of the glossary a copy is explained under */
export const copyTerm = (id: string): string => {
  if (/^q(8_0|4_k_m)$/.test(id)) return 'q8-0-and-q4-k-m';
  return /^q\d/.test(id) ? 'quantization' : 'honest-and-damaged-copies';
};
/* the controls' engines, in the site's words */
export const ENGINE: Readonly<Record<string, string>> = { vllm: 'vLLM', 'llama.cpp': 'llama.cpp' };
