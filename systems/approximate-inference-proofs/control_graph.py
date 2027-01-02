"""GPT-2's graph of a changed model, for the MODEL controls only (STANDARD.md §6.2).

  python control_graph.py OUT MODEL_DIR

Upstream's `tools/convert_gpt2.py make 1` holds the model to the published files' digests, so it
refuses W'. This calls the function that command calls after that check. The adapter uses it only
in a job whose `control` is C3 or P1, never for a session.
"""

import sys
from pathlib import Path

sys.path.insert(0, "../tools")  # the working directory is upstream's circuit/

import convert_gpt2

out, model_dir = sys.argv[1:]
convert_gpt2.pinned_tools()
Path(out).write_bytes(convert_gpt2.build(1, model_dir).SerializeToString())
