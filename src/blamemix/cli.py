from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

from blamemix import __version__
from blamemix.bench import run_bench
from blamemix.search import Report, find


def command_evaluator(command: list[str], changes: dict[str, dict], cwd: Path):
    """Run your script once per batch. It reads a JSON request and prints JSON scores."""

    def evaluate(mix, ids):
        settings = {n: c["new" if n in mix else "old"] for n, c in changes.items()}
        done = subprocess.run(
            command,
            input=json.dumps({"settings": settings, "examples": ids}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=cwd,
        )
        if done.returncode:
            raise ValueError(f"the command failed: {done.stderr.strip()[-500:]}")
        try:
            scores = json.loads(done.stdout.strip().splitlines()[-1])
            return [float(s) for s in scores]
        except (IndexError, TypeError, ValueError):
            raise ValueError("the last line of output must be a JSON list of scores") from None

    return evaluate


def show(report: Report) -> None:
    print(f"The new system scores {report.drop:.1%} lower than the old one.")
    if report.status == "no regression":
        print("That is not a clear regression, so there is nothing to blame.")
    for b in report.blames:
        names = " + ".join(b.mix)
        together = "together " if len(b.mix) > 1 else ""
        print(f"\nBLAME  {names}")
        print(f"  {together}enough to lose {b.drop:.1%} on the old system")
        if len(b.mix) > 1 and b.needed:
            print("  none of them does it with one of the others missing")
    if report.innocent:
        print(f"\nCleared: {', '.join(report.innocent)}")
    if report.fixed_without is False:
        print("The remaining changes still look broken.")
    if report.status == "out of budget":
        print("\nStopped: the budget ran out before the search was finished.")
    print(f"\n{report.calls:,} evaluations", end="")
    print(f", {report.unsure} close calls" if report.unsure else "")


def _find(args) -> int:
    path = Path(args.experiment)
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    for key in ("command", "examples", "changes"):
        if key not in config:
            raise ValueError(f"{path} needs {key!r}")
    changes = config["changes"]
    for name, change in changes.items():
        if not isinstance(change, dict) or {"old", "new"} - set(change):
            raise ValueError(f"change {name!r} needs 'old' and 'new'")
    command = config["command"]
    if isinstance(command, str):
        command = shlex.split(command)
    report = find(
        command_evaluator(command, changes, path.resolve().parent),
        list(changes),
        config["examples"],
        args.budget or config.get("budget"),
        config.get("batch", 20),
    )
    show(report)
    if args.out:
        data = {**vars(report), "blames": [vars(b) for b in report.blames]}
        Path(args.out).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {"found": 1, "no regression": 0}.get(report.status, 3)


def _bench(args) -> int:
    result = run_bench(20 if args.quick else args.repeats, workers=args.workers)
    print(f"{result['changes']} changes, {result['examples']} examples, {result['repeats']} runs")
    for kind, methods in result["faults"].items():
        print(f"\n{kind}")
        for name, m in methods.items():
            print(f"  {name:<18} right {m['right']:>4}   {m['mean_calls']:>7,} evaluations")
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="blamemix", description="Find which mix of changes broke an AI system"
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("find", help="search an experiment; exit 1 if a culprit was found")
    p.add_argument("experiment", help="a TOML file, see examples/")
    p.add_argument("--budget", type=int, help="most evaluations to spend")
    p.add_argument("--out")
    p.set_defaults(run=_find)
    p = sub.add_parser("bench", help="find planted faults in a simulated system")
    p.add_argument("--quick", action="store_true")
    p.add_argument("--repeats", type=int, default=100)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out")
    p.set_defaults(run=_bench)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (ValueError, OSError) as error:
        print(f"blamemix: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
