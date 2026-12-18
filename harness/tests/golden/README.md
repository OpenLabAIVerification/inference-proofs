# Golden files

| File | Inputs |
|---|---|
| `corpus-window-v1-seed0-count3-L8.jsonl` | Output of `corpus_window_v1` over `fixtures/prompts/corpus-a.txt` followed by `corpus-b.txt` (read as text and joined by a single LF), using the toy tokenizer `fixtures/prompts/tokenizer.json` with count 3, length 8, and seed 0. |
| (none stored) | `test_site_golden.py`: the files `iproofs site data` writes from v1.0's stored records boarded by the further-reply rule are the same bytes twice, and the same in a copy of the tree with no git (CLI-4). |

The prompt-set golden file is only updated alongside a new generator version (STANDARD.md §3.2).
