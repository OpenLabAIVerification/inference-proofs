"""The end token rule (STANDARD.md §3.1): a system whose reply writer ends a reply at the model's
end tokens declares them, and is proved on the replies it writes, at most the request's tokens, a
shorter one ending at a declared end token; every other system keeps exactly the request's
tokens. Each case is worked by hand."""

from pathlib import Path

import pytest

from iproofs.adapter import check_requests
from iproofs.derive import EndedEarly, ended_early, tokens_per_proof
from iproofs.end_tokens import (
    end_tokens_problems,
    manifest_block,
    recorded_ends,
    reply_problem,
    row_ends,
)
from iproofs.errors import IProofsError
from iproofs.model import (
    AdapterOut,
    EndTokens,
    ProofEntry,
    Shape,
    StartTokenSource,
    System,
    UpstreamSpec,
    load,
)
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
PIN = "c0b901329435f3060a9b98720529ef1d5575ae69"
ENDS = frozenset({200001, 200007, 200008})
QUOTE = "or if it names none at 2, 11, 200001, 200007 or 200008"


def system(ids: tuple[int, ...] = (200001, 200007, 200008), *, upstream: bool = True) -> System:
    pinned = UpstreamSpec(repo="anthropics/FlashProve", url="https://github.com/anthropics/"
                          "FlashProve", commit=PIN) if upstream else None  # fmt: skip
    tokens = EndTokens(ids=ids, source=StartTokenSource(file="spec/ENDS.md", line=49, quote=QUOTE))
    return System(schema="system/1", name="flashprove", kind="prover", contract="adapter/1",
                  workloads=("l1-maverick-p512-o512-b120",), deterministic_proofs=False,
                  incremental_proofs=False, forbidden_flags=(), upstream=pinned,
                  end_tokens=tokens)  # fmt: skip


def out(*replies: tuple[int, list[int]]) -> AdapterOut:
    entries = tuple(ProofEntry(proof_id=f"p{k}", request_index=i, parts=("p",),
                               claimed_output=tuple(r))
                    for k, (i, r) in enumerate(replies))  # fmt: skip
    return AdapterOut(schema="adapter-out/1", contract="adapter/1", subcommand="prove",
                      phases=(), warnings=(), proofs=entries)  # fmt: skip


# ---------------------------------------------------------------- INV-REQ-2


@pytest.mark.parametrize(
    ("reply", "ok"),
    [
        ([5, 6, 7, 8], True),  # the request's 4 tokens, no end token
        ([5, 6, 7, 200008], True),  # 4 tokens ending at an end token
        ([5, 200001], True),  # 2 tokens, ended early at an end token
        ([200007], True),  # the end token first: 1 token
        ([5, 6, 7], True),  # cut short of a control token: the verifier's to judge (§5.1)
        ([5, 200001, 7], False),  # an end token before the last
        ([5, 200001, 7, 8], False),  # likewise, at the request's length
        ([], False),  # no reply
        ([5, 6, 7, 8, 200001], False),  # longer than the request
    ],
)
def test_a_declaring_system_s_reply_has_no_end_token_before_its_last(
    reply: list[int], ok: bool
) -> None:
    assert (reply_problem(reply, 4, ENDS) is None) == ok


def test_a_system_that_declares_none_keeps_exactly_the_request_s_tokens() -> None:
    assert reply_problem([5, 6, 7, 8], 4, None) is None
    assert reply_problem([5, 6, 7, 200008], 4, None) is None  # an end token is a token
    assert reply_problem([5, 200001], 4, None) is not None
    with pytest.raises(IProofsError, match=r"INV-REQ-2.*\{1: 2\}"):
        check_requests(out((0, [5, 6, 7, 8]), (1, [5, 200001])), 4, 2)


def test_check_requests_joins_a_request_s_proofs_before_it_reads_the_end() -> None:
    """Request 0 is proved in two parts, [5, 6] and [200001]: one reply of 3 tokens that ended
    at 200001; request 1's parts [5, 200001] and [7] put the end token before the last."""
    check_requests(out((0, [5, 6]), (0, [200001]), (1, [5, 6, 7, 8])), 4, 2, ENDS)
    with pytest.raises(IProofsError, match=r"INV-REQ-2.*\{1: "):
        check_requests(out((0, [5, 6, 7, 8]), (1, [5, 200001]), (1, [7])), 4, 2, ENDS)


# ---------------------------------------------------------------- declaration and records


def test_the_system_example_and_flashprove_declare_the_end_tokens() -> None:
    for path in ("schema/system/examples/valid/end-tokens.yaml", "systems/flashprove/system.yaml"):
        found = load(ROOT / path, REGISTRY)
        assert isinstance(found, System)
        assert found.end_tokens is not None
        assert set(found.end_tokens.ids) == ENDS
        assert end_tokens_problems(found) == []


def test_end_tokens_gate() -> None:
    assert end_tokens_problems(system()) == []
    assert len(end_tokens_problems(system((200001, 200009)))) == 1  # 200009 is not in the quote
    assert len(end_tokens_problems(system((20000,)))) == 1  # no whole number of the quote
    assert len(end_tokens_problems(system(upstream=False))) == 1  # no pin to build the link


def test_the_manifest_records_the_ids_and_their_link_at_the_pin() -> None:
    block = manifest_block(system((200008, 200001, 200007)))
    assert block is not None
    assert block["ids"] == [200001, 200007, 200008]
    assert block["source"] == {
        "file": "spec/ENDS.md", "line": 49, "quote": QUOTE,
        "url": f"https://github.com/anthropics/FlashProve/blob/{PIN}/spec/ENDS.md#L49"}  # fmt: skip
    assert recorded_ends({"end_tokens": block}) == ENDS
    assert recorded_ends({}) is None


def test_a_row_reads_its_end_tokens_from_its_counted_sessions() -> None:
    block = {"end_tokens": {"ids": sorted(ENDS)}}
    assert row_ends([block, block]) == ENDS
    assert row_ends([{}, {}]) is None
    with pytest.raises(IProofsError, match="different end tokens"):
        row_ends([block, {}])


# ---------------------------------------------------------------- figures


def test_a_short_reply_binds_its_own_tokens() -> None:
    """§3.1, INV-TOK-1: 1 start token + 512 prompt tokens, and a reply of 300 that ended early."""
    shape = Shape(prompt_tokens=512, output_tokens=512, batch_size=120, batches_per_session=1,
                  context_window=1025)  # fmt: skip
    assert tokens_per_proof("prompt_plus_output", shape, None, "p", 1, 300) == (513, 300)
    assert tokens_per_proof("prompt_plus_output", shape, None, "p", 1) == (513, 512)


def test_ended_early_counts_by_hand() -> None:
    """Three sessions of 3 replies, a request of 512 tokens: [512, 300, 512] ends 1 early and
    proves 1,324 tokens; [512, 512, 512] none and 1,536; [32, 507, 512] 2 and 1,051. In all, 3
    ended early and 3,911 tokens proved."""
    found = ended_early([[512, 300, 512], [512, 512, 512], [32, 507, 512]], 512)
    assert found == EndedEarly(3, 3911, ((1, 1324), (0, 1536), (2, 1051)))
    with pytest.raises(IProofsError):
        ended_early([[513]], 512)
