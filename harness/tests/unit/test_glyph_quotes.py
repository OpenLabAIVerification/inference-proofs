"""§8.1: every quote of a properties file is at the pin."""

from pathlib import Path

import pytest

from iproofs.glyph import properties_problems


@pytest.mark.parametrize("field", ["level_statement", "verifiers", "notion"])
def test_quote_off_the_pin_fails(tmp_path: Path, field: str) -> None:
    pin = "a" * 40
    quote = {"url": f"https://github.com/o/r/blob/{'b' * 40}/README.md", "text": "t"}
    doc = {"system": tmp_path.name, "upstream": {"repo": "o/r", "commit": pin},
           field: {"quotes": [quote]}}  # fmt: skip
    problems = properties_problems(doc, tmp_path, pin)
    assert problems == [f"quote url {quote['url']} is not under https://github.com/o/r/blob/{pin}/"]
