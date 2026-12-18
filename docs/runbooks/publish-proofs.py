"""Publish one run's proofs and verifier files to the public dataset, then write its record.

    uv run --extra fetch python docs/runbooks/publish-proofs.py RUN_DIR \\
        --repo ORG/NAME --path FOLDER --from SOURCE [SOURCE ...] [--dry-run]

RUN_DIR holds the run's records (run.json, manifest.json); `published.json` is written there
(STANDARD.md §5.1). Each SOURCE is a directory or a `.tar` that may hold the run's bytes: a kept
run's `io/proofs` and `commitment/verifier`, a job's `.archive/` tars, or the run directory as
the job stored it. Proofs and verifier files are found by content (iproofs.published.plan), so
naming and layout do not matter and nothing of the prover's is ever sent. FOLDER is the run's
folder in the dataset, `runs/<job folder>/<system>/<run id at the job>` by convention: unique, and
never rewritten by `iproofs results import`. The upload is one commit; before the record is
written, every file at that revision is checked against the manifest's sha256 (from the Hub's
LFS metadata, or by download for a small file stored in git). A proof no source holds is listed
in `not_kept`. HF_TOKEN must allow writing to the dataset; the dataset is created public.
"""

import argparse
import hashlib
import sys
import tempfile
from pathlib import Path
from typing import Any

from huggingface_hub import CommitOperationAdd, HfApi
from huggingface_hub.errors import EntryNotFoundError

from iproofs.published import Plan, plan, record, write_record
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]
CARD = Path(__file__).with_name("proofs-dataset.md")  # the dataset's README.md


def remote_files(api: HfApi, repo: str, path: str, revision: str | None) -> dict[str, Any]:
    """Every file under `path` at `revision`, by its path relative to `path`."""
    try:
        tree = api.list_repo_tree(repo, path, recursive=True, expand=True, revision=revision,
                                  repo_type="dataset")  # fmt: skip
        return {f.path[len(path) + 1 :]: f for f in tree if hasattr(f, "size")}
    except EntryNotFoundError:
        return {}


def remote_digest(api: HfApi, repo: str, revision: str, f: Any) -> str:
    """A file's sha256 at `revision`: the Hub's LFS record, or its bytes for a file in git."""
    if f.lfs is not None:
        return "sha256:" + str(f.lfs.sha256)
    local = api.hf_hub_download(repo, f.path, repo_type="dataset", revision=revision)
    return "sha256:" + hashlib.sha256(Path(local).read_bytes()).hexdigest()


def send(api: HfApi, repo: str, path: str, p: Plan) -> str:
    """One commit of the files `p` plans that the folder lacks (the card too, if the dataset
    has none); returns the revision that holds them."""
    there = remote_files(api, repo, path, None)
    ops = [CommitOperationAdd(f"{path}/{rel}", str(local)) for rel, (local, _) in p.files.items()
           if rel not in there or there[rel].size != local.stat().st_size]  # fmt: skip
    if "README.md" not in {f.path for f in api.list_repo_tree(repo, repo_type="dataset")}:
        ops.append(CommitOperationAdd("README.md", str(CARD)))
    if not ops:
        return str(api.repo_info(repo, repo_type="dataset").sha)
    message = f"{path}: proofs and verifier files"
    return str(api.create_commit(repo, ops, repo_type="dataset", commit_message=message).oid)


def wrong_files(api: HfApi, repo: str, path: str, revision: str, p: Plan) -> list[str]:
    """The folder at `revision` against the plan: each file missing, of another size or
    sha256, or there and not planned."""
    there = remote_files(api, repo, path, revision)
    wrong = sorted(set(there) - set(p.files))
    for rel, (local, digest) in p.files.items():
        f = there.get(rel)
        if (
            f is None
            or f.size != local.stat().st_size
            or remote_digest(api, repo, revision, f) != digest
        ):
            wrong.append(rel)
    return wrong


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--repo", required=True, help="the public dataset, ORG/NAME")
    ap.add_argument("--path", required=True, help="the run's folder in the dataset")
    ap.add_argument("--from", dest="sources", type=Path, nargs="+", required=True)
    ap.add_argument("--dry-run", action="store_true", help="plan and print; send nothing")
    args = ap.parse_args()
    registry = SchemaRegistry.from_tree(ROOT / "schema")
    path = args.path.strip("/")
    with tempfile.TemporaryDirectory(prefix="publish-") as scratch:
        p = plan(args.run_dir, args.sources, Path(scratch))
        size = sum(f.stat().st_size for f, _ in p.files.values())
        print(f"{args.run_dir.name}: {len(p.proofs)} proofs, {len(p.verifier_files)} verifier "
              f"files, {size} bytes; not kept: {len(p.not_kept)} {p.not_kept[:5]}")  # fmt: skip
        if args.dry_run:
            return 0
        api = HfApi()
        api.create_repo(args.repo, repo_type="dataset", private=False, exist_ok=True)
        extra = sorted(set(remote_files(api, args.repo, path, None)) - set(p.files))
        if extra:
            print(f"{path} already holds {extra[0]}, which this run does not publish; stopping")
            return 1
        revision = send(api, args.repo, path, p)
        wrong = wrong_files(api, args.repo, path, revision, p)
        if wrong:
            print(f"{path} at {revision}: {len(wrong)} files missing or different, e.g. "
                  f"{wrong[0]}; no record written")  # fmt: skip
            return 1
        repository = f"https://huggingface.co/datasets/{args.repo}"
        doc = record(args.run_dir, p, repository, revision, path)
        print(write_record(args.run_dir, doc, registry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
