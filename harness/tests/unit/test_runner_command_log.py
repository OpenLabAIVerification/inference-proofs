"""The command log (STANDARD.md §5.2): the runner keeps the adapter's /io/commands.jsonl,
redacted, as logs/commands.jsonl with its digest, each line with its call and GPU count
(§11.1), and fails a measured run whose upstream command carries a forbidden flag (POL-1 at
run time)."""

import hashlib
import json
from pathlib import Path

from iproofs.adapter import InProcessRunner, StepResult
from iproofs.runner import JobSpec, Runner
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
FAKE = ROOT / "systems/fake"
UPSTREAM = {
    "IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
    "IPROOFS_FAKE_DELAY_S": "0.02",
}
# built here, so gate G9 does not read this file as holding one
TOKEN = "hf_" + "A1b2C3d4" * 5


class LogsAfter:
    """Appends one more upstream command to the prove call's command log."""

    def __init__(self, argv: list[str]) -> None:
        self.argv = argv
        self.inner = InProcessRunner(FAKE / "entrypoint", REGISTRY, env=UPSTREAM)

    def run(self, image: str, subcommand: str, io_dir: Path, **kw: object) -> StepResult:
        result = self.inner.run(image, subcommand, io_dir, **kw)  # type: ignore[arg-type]
        if subcommand == "prove":
            with (io_dir / "commands.jsonl").open("a") as f:
                f.write(json.dumps({"argv": self.argv, "cwd": "/io", "exit_code": 0}) + "\n")
        return result


def run(tmp_path: Path, argv: list[str]) -> Path:
    spec = JobSpec(system="fake", workload="fake-tiny-ci", workload_version=1, profile="ci-cpu",
                   repetition=1, control_suite=False, results_root=str(tmp_path),
                   release="v0.1")  # fmt: skip
    runner = Runner(LogsAfter(argv), root=ROOT, registry=REGISTRY,
                    image="local/in-process@sha256:" + "0" * 64)  # fmt: skip
    return runner.run(spec)


def test_command_log_is_kept_redacted_with_its_digest(tmp_path: Path) -> None:
    run_dir = run(tmp_path, ["fake-prover", "--hf-token", TOKEN])
    doc = json.loads((run_dir / "run.json").read_text())
    assert doc["status"] == "completed"
    text = (run_dir / "logs/commands.jsonl").read_text()
    assert TOKEN not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert lines[0]["argv"][:2] == ["fake-prover", "prove"]  # the fake adapter's own line
    calls = {(x.pop("sub"), x.pop("devices")) for x in lines}
    assert calls == {("prove", 0), ("verify", 0)}  # no GPU bound on this host
    ours = [x for x in lines if x["argv"][:2] == ["fake-prover", "--hf-token"]]
    assert [x["argv"][2] for x in ours] == ["<redacted:token>"]
    # the digest is of the lines the adapter wrote: each a sort_keys dump, ours with its token
    ours[0]["argv"][2] = TOKEN
    raw = "".join(json.dumps(x, sort_keys=True) + "\n" for x in lines)
    digests = dict(x.split("\t") for x in (run_dir / "digests.txt").read_text().splitlines())
    expected = "sha256:" + hashlib.sha256(raw.encode()).hexdigest()
    assert digests["logs/commands.jsonl"] == expected


def test_forbidden_flag_in_a_measured_run_fails_it(tmp_path: Path) -> None:
    run_dir = run(tmp_path, ["/bin/sh", "-c", "fake-prover --unsound-skip-tag"])
    doc = json.loads((run_dir / "run.json").read_text())
    assert doc["status"] == "failed"
    assert (doc["failure"]["kind"], doc["failure"]["step"]) == ("policy", "prove")
    assert "--unsound-skip-tag" in (run_dir / "logs/commands.jsonl").read_text()
