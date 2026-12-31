"""The verifier's own instance, without the model: `instance.json` from prompt and `cm.json`.

  python verifier_instance.py OUT STORE_DIR F_X MARGIN_T PROMPT_IDS REPLY_LEN

Runs in upstream's Python with upstream's `circuit/` as the working directory, and calls the
functions `script.generate` calls for this file. That script also asks for the model, which `verify`
never sees (STANDARD.md §6.4). To be replaced by upstream's own option once a pin has it.
"""

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, "")  # upstream's circuit/, as `python -m` has it

from v2.store import Store
from v3 import write
from v3.gpt2 import GPT2, walk

out, store, f_x, margin_t, prompt, reply_len = sys.argv[1:]
ids = [int(t) for t in prompt.split(",")]
g = walk(GPT2(), Store(store), len(ids), int(reply_len))
instance = write.instance(g, ids, int(f_x), Fraction(margin_t))
Path(out).write_text(write.instance_text(instance, g.templates))
