"""Proved precision computed from a prover's weight format (STANDARD.md §4.2 #20): where the
format fixes the bits each active weight takes, the board computes them here rather than reading
a typed number.

`int8-matrices-int32-row-scales` is the integer GPT-2 file of zkvm-inference's SPEC-0003 §5.2:
per block, the int8 matrices ATTN_W (3d x d), PROJ_W (d x d), FC_W (F x d) and MPROJ_W (d x F),
then once HEAD_W (V x d); one int32 multiplier for each row of each product (ATTN_M, PROJ_M,
FC_M, MPROJ_M, HEAD_M) and one for each row of HEAD_W read as the token embedding (EMB_M). Every
weight is active on a dense model. Biases, LayerNorm gains, the position table and the lookup
tables are not weights' scales and are left out."""

import dataclasses

from iproofs.errors import ErrorKind, IProofsError

INT8_ROW_SCALES = "int8-matrices-int32-row-scales"
FORMATS = (INT8_ROW_SCALES,)


@dataclasses.dataclass(frozen=True, slots=True)
class Int8RowScales:
    """The counts of SPEC-0003 §5.2 for a GPT-2 shape: `layers` blocks of width `d_model`, MLP
    width `d_mlp`, vocabulary `vocab`."""

    layers: int
    d_model: int
    d_mlp: int
    vocab: int

    @property
    def int8_entries(self) -> int:
        """N8 of §5.2: L (4 d^2 + 2 d F) + V d."""
        d, f = self.d_model, self.d_mlp
        return self.layers * (4 * d * d + 2 * d * f) + self.vocab * d

    @property
    def row_scales(self) -> int:
        """The int32 multipliers, one a matrix row: L (3d + d + F + d) + 2 V."""
        d, f = self.d_model, self.d_mlp
        return self.layers * (3 * d + d + f + d) + 2 * self.vocab

    @property
    def bits(self) -> float:
        """Bits a weight takes: its int8 entry and its share of its row's int32 multiplier."""
        return (8 * self.int8_entries + 32 * self.row_scales) / self.int8_entries


def computed_bits(fmt: str, shape: dict[str, int]) -> float:
    """§4.2 #20: the bits a weight takes in `fmt` at `shape` (the claim card's
    `precision.computed`)."""
    if fmt != INT8_ROW_SCALES:
        raise IProofsError(ErrorKind.CONFIG, f"no weight format {fmt!r} to compute bits from")
    return Int8RowScales(**shape).bits
