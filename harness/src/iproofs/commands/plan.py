"""`iproofs plan check PLAN [--job ID]` and `iproofs plan command PLAN --job ID` (STANDARD.md §10,
§13).

`check` prints each limit beside the slowest stored call it guards and each job's cost (seconds
times the profile's rate, from `reference/<release>.yaml`), and refuses (exit 2) what
`iproofs validate` refuses in the plan; with `--job`, also every empty entry the job rests on.
`command` prints the job's `hf jobs run` argv, refused when the bucket has no room for it:
`docs/runbooks/hf-job.sh launch` runs it after `check --job` and its own tree checks.
"""

import argparse
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from iproofs.commands import Command

if TYPE_CHECKING:
    from iproofs.plan import Plan
    from iproofs.schema import SchemaRegistry


def register(sub: "argparse._SubParsersAction[argparse.ArgumentParser]", command: Command) -> None:
    group = sub.add_parser("plan", help="plans and paid jobs (STANDARD.md §10)")
    actions = group.add_subparsers(dest="plan_command", required=True, metavar="ACTION")
    p = command("check", "check a plan, print its limits and costs", actions, "plan check")
    p.add_argument("plan", help="systems/<name>/plan.yaml or reference/<release>-plan.yaml")
    p.add_argument("--job", help="refuse every empty entry this job rests on (before a launch)")
    p.set_defaults(handler=plan_check)
    p = command("command", "print the hf jobs run argv of a job", actions, "plan command")
    p.add_argument("plan")
    p.add_argument("--job", required=True)
    p.add_argument("--commit", required=True, help="the full commit the job clones")
    p.add_argument("--bucket", required=True, help="<namespace>/<bucket> the job uploads to")
    p.add_argument("--secrets-file", required=True, help="holds HF_TOKEN for the upload")
    p.add_argument("--used-bytes", type=int, required=True, help="what the bucket holds now")
    p.add_argument("-z", action="store_true", help="NUL-separated, for hf-job.sh launch")
    p.set_defaults(handler=plan_command)


def _load(path: str) -> "tuple[Path, SchemaRegistry, Plan]":
    from iproofs.plan import load_plan_file  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    root = repo_root(Path.cwd())
    registry = SchemaRegistry.from_tree(root / "schema")
    rel = (Path.cwd() / path).resolve().relative_to(root).as_posix()
    return root, registry, load_plan_file(root, rel, registry)


def plan_check(args: argparse.Namespace) -> int:
    from iproofs.plan import (  # noqa: PLC0415
        describe_limits,
        job_problems,
        measured_calls,
        plan_cost,
        plan_problems,
        require,
        total_usd,
    )

    root, registry, plan = _load(args.plan)
    measured = measured_calls(root)
    if plan.system is not None:
        for line in describe_limits(plan, measured.get(plan.system, {})):
            print(line)
    costs = plan_cost(plan, root)
    for c in costs:
        shown = (f"{c.seconds:g} s x {c.usd_per_hour:g} USD/hour = {c.usd:.2f} USD"
                 if c.usd is not None else f"no cost: {c.reason}")  # fmt: skip
        print(f"job {c.job} on {c.flavor}: {shown}")
    total, unpriced = total_usd(costs)
    print(f"campaign estimate: {total:.2f} USD over {len(costs) - unpriced} priced jobs; "
          f"{unpriced} without a cost")  # fmt: skip
    problems = (job_problems(plan, root, registry, args.job) if args.job
                else plan_problems(plan, root, registry, measured=measured))  # fmt: skip
    require(problems, f"{plan.path}" + (f", job {args.job}" if args.job else ""))
    return 0


def plan_command(args: argparse.Namespace) -> int:
    from iproofs.plan import job_command  # noqa: PLC0415

    _, _, plan = _load(args.plan)
    argv = job_command(plan, args.job, commit=args.commit, bucket=args.bucket,
                       secrets=args.secrets_file, used_bytes=args.used_bytes)  # fmt: skip
    if args.z:
        sys.stdout.write("".join(f"{a}\0" for a in argv))
    else:
        print(shlex.join(argv))
    return 0
