# guide/model.md: the Maverick revision dff10dcb is not a commit of meta-llama/Llama-4-Maverick-17B-128E-Instruct

At c0b901329435f3060a9b98720529ef1d5575ae69 (0.20.0), `guide/model.md` line 9 names:

```
| Llama 4 Maverick (Meta), bf16 | [meta-llama/Llama-4-Maverick-17B-128E-Instruct](https://huggingface.co/meta-llama/Llama-4-Maverick-17B-128E-Instruct) | dff10dcbf5f6c311daf14b037cb3dc51ed94c832 |
```

and line 15 fetches it with:

```
hf download REPOSITORY --revision REVISION --local-dir CHECKPOINT
```

With an account that has been granted access to the repository, the Hub answers `{"error":"Invalid rev id: dff10dcbf5f6c311daf14b037cb3dc51ed94c832"}` for that revision (`/api/models/meta-llama/Llama-4-Maverick-17B-128E-Instruct/revision/dff10dcbf5f6c311daf14b037cb3dc51ed94c832`, checked on 2026-12-18), so the download stops before any file. The same id is not a revision of `meta-llama/Llama-4-Maverick-17B-128E-Instruct-FP8`, `meta-llama/Llama-4-Maverick-17B-128E` or `unsloth/Llama-4-Maverick-17B-128E-Instruct` either. The repository has one branch, `main`, no tags, and seven commits, from `dd118b0c` (2025-04-05, a squash of its history) to `73d14711bcc77c16df3470856949c3764056b617` (2025-05-22, "small fix on the jinja template"); none starts with `dff10dcb`. The Nemotron row's revision, `2dc98e2afe4face0e4ce40972a915c45368bd34a`, resolves.

The line came in with cb71ef06 ("FlashProve 2 (0.20.0)").

We use `73d14711bcc77c16df3470856949c3764056b617`, the repository's `main`. At that commit the files the code reads from CHECKPOINT have these sha256 (the Hub's LFS oid for the shards and `tokenizer.json`, the sha256 of the fetched bytes for the others):

| File | sha256 |
|---|---|
| `config.json` | `793d9ac715167b775b1426244d8b02e59872dbf8b46ef70bab5cdad0311065c8` |
| `generation_config.json` | `bab4cab48a19ec65f3c0bca3a39ba7a663bae7766e88f41c8d6dc8cf3cbf6dc3` |
| `model.safetensors.index.json` | `40d9c9d803a9e0c6416cc44d438a50bd60658c05b0971b8d6a4d6625255fc7fa` |
| `tokenizer.json` | `172c9eb4beafc72601690da3ccfcede5c2e6806a8d5ec1fca33e22acea8023a4` |
| `tokenizer_config.json` | `6ad41db74e6e7ed16ff738172fc55859a0d9a1a84a146ad97afedc365ffe105f` |
| `special_tokens_map.json` | `39aa13d7e53f700671e7af6464a745ed2d23ac3d2edba757a77b28ecb9a615cf` |
| `chat_template.jinja` | `fb76136a36a8422930f25fbe3326e9ae0d67e82259c7917b1b71d18ae6934cef` |

and the 55 shards `model-000NN-of-00055.safetensors` as the Hub lists them at that commit.

`run/convert.py` lists the sum of `ten` "Of the revisions in guide/model.md" (lines 36-41), so we can't tell from the repository whether `be869eb91e6ea15c4022f9ca1cb8c791dbcb670525d3acc7fa2581f58af3d671` was made from these files. Could you say which commit of Meta's repository the conversions were made from, or put `73d14711...` in the guide if it was that one? If the files came from somewhere else, the sha256 of `config.json`, `generation_config.json` and the shards' index would let others check that they have the same checkpoint.

Until then we convert `73d14711...` and record `run/convert.py`'s last line as it prints it, listed or not.
