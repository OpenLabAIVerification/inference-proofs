"""`iproofs site data`: the data the site is built from (STANDARD.md §12).

The site is the application in `web/app/`, built and prerendered by Node from the files this
command writes into `web/app/data/` (committed: the host runs no Python). `view.site_view`
computes every value the site prints from the level file, a board file (a release's, or a
preview's), the claim cards and the authored words of `web/content/` (`inputs` reads them; no
git call, no clock). From that view:

- view.json: the view, whole;
- ip.json: the view reduced to what a card prints (`cards.summary`): every figure copied from the
  board with its unit, n and range, or null with its reason;
- prover.json: each row's criteria, kept trials and Cost and Fidelity notes (`cards.provers`);
- learn.json: the rules behind a row in plain sentences (`learn.learn_words`);
- note.json: what the data is when it is not a release's, else null.
"""

from collections.abc import Mapping
from pathlib import Path

from iproofs.errors import ErrorKind, IProofsError
from iproofs.serialize import write_text
from iproofs.site.cards import as_json, provers, summary
from iproofs.site.inputs import REPOSITORY
from iproofs.site.learn import learn_words
from iproofs.site.names import names

__all__ = ["DATA", "NOTES", "REPOSITORY", "data"]

DATA = "web/app/data"
# what the cards print about their data (note.json): none for a release's, the preview's words for
# records that are not results (preview/build.py)
NOTES: Mapping[str, Mapping[str, str] | None] = {
    "none": None,
    "preview": {
        "tag": "Preview",
        "text": "Development sessions for the release after v1.0, not results.",
    },
}


def data(root: Path, out: Path, board: Path, note: str = "none") -> list[Path]:
    """Write the site's data for the tree `root` into `out` from the board file `board`; returns
    the files written, in order."""
    from iproofs.site.view import site_view  # noqa: PLC0415 (view reads the release tree)

    if note not in NOTES:
        raise IProofsError(ErrorKind.CONFIG, f"site: no note {note!r} (one of {', '.join(NOTES)})")
    view = site_view(root, board)
    n = names(root)
    files = {
        "view.json": view,
        "ip.json": summary(view, n),
        "prover.json": provers(root, view, n),
        "learn.json": learn_words(root, view, n),
        "note.json": NOTES[note],
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        write_text(out / name, as_json(value))
    return [out / name for name in files]
