"""Top-token scores built by hand (STANDARD.md §7.4), for the FIDELITY check and §8.4's steps."""

from iproofs.top_token import RungScores, score_key

IDENTITY = "sha256:" + "1" * 64
PROMPTS = "sha256:" + "2" * 64


class Tops:
    """`add` gives a set's replies, each of 512 distinct tokens (every position fresh), with the
    reference's top token equal to the reply's on its first k positions and another token after,
    so the reply's agreement is k / 512."""

    def __init__(self) -> None:
        self.scores: dict[str, tuple[int, ...]] = {}
        self.sets = 0

    def add(self, agree: list[int]) -> list[list[int]]:
        self.sets += 1
        out = []
        for i, k in enumerate(agree):
            reply = [10**7 * self.sets + 1000 * i + j for j in range(512)]
            top = tuple(t if j < k else t + 1 for j, t in enumerate(reply))
            self.scores[score_key(IDENTITY, PROMPTS, i, reply)] = top
            out.append(reply)
        return out

    def rung(self) -> RungScores:
        return RungScores(("run-1.json",), {}, IDENTITY, PROMPTS, 512, self.scores)
