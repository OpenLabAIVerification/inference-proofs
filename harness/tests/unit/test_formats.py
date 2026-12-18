"""§4.2 #20: the bits a weight takes, computed from a weight format the publisher states."""

import pytest

from iproofs.errors import IProofsError
from iproofs.formats import INT8_ROW_SCALES, Int8RowScales, computed_bits

GPT2 = {"layers": 12, "d_model": 768, "d_mlp": 3072, "vocab": 50257}


def test_gpt2_int8_matrices_with_row_scales() -> None:
    """SPEC-0003 §5.2 at GPT-2's shape: N8 = 12 (4 x 768^2 + 2 x 768 x 3,072) + 50,257 x 768 =
    123,532,032 int8 entries, as the spec states; one int32 multiplier a row,
    12 (3 x 768 + 768 + 3,072 + 768) + 2 x 50,257 = 183,458; so 8 + 32 x 183,458 / 123,532,032
    = 8.04752... bits a weight."""
    f = Int8RowScales(**GPT2)
    assert (f.int8_entries, f.row_scales) == (123_532_032, 183_458)
    assert computed_bits(INT8_ROW_SCALES, GPT2) == pytest.approx(8 + 5_870_656 / 123_532_032)


def test_an_unknown_format_is_refused() -> None:
    with pytest.raises(IProofsError, match="no weight format"):
        computed_bits("fp4", GPT2)
