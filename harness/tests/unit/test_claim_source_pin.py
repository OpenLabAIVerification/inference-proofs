"""INV-CLAIM-3 (STANDARD.md §4.4): a source ending in `@<40 hex>` is at the card's pin only when
that hash is the card's own upstream commit."""

import shutil
from pathlib import Path

from test_claim_validate import CARD, COMMIT, DOC

from iproofs.schema import SchemaRegistry
from iproofs.validate import check_claim

ROOT = Path(__file__).resolve().parents[3]


def rules(tmp_path: Path, source: str) -> list[str]:
    system = tmp_path / "systems/fake"
    system.mkdir(parents=True)
    shutil.copy(ROOT / "schema/system/examples/valid/fake.yaml", system / "system.yaml")
    (system / "claim.yaml").write_text(CARD.replace(f'  relation: "{DOC}"',
                                                    f'  relation: "{source}"'))  # fmt: skip
    registry = SchemaRegistry.from_tree(ROOT / "schema")
    return [f.rule for f in check_claim(system / "claim.yaml", tmp_path, registry)]


def test_path_at_another_commit_fails(tmp_path: Path) -> None:
    assert rules(tmp_path, f"docs/notes.md@{'f' * 40}") == ["INV-CLAIM-3"]


def test_path_at_the_cards_commit_passes(tmp_path: Path) -> None:
    assert rules(tmp_path, f"docs/notes.md@{COMMIT}") == []
