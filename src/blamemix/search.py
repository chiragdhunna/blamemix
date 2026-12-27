"""Search for the smallest mixes of changes that break the system."""

from __future__ import annotations

from dataclasses import dataclass, field

from blamemix.measure import Evaluate, Meter, OutOfBudget


@dataclass
class Blame:
    mix: tuple[str, ...]  # these changes together are enough to break the old system
    drop: float
    needed: bool  # every one of them is needed


@dataclass
class Report:
    status: str  # "found", "no regression", "unclear" or "out of budget"
    drop: float
    blames: list[Blame] = field(default_factory=list)
    innocent: tuple[str, ...] = ()
    fixed_without: bool | None = None  # does the new system work with the blamed mixes undone?
    calls: int = 0
    unsure: int = 0  # decisions made on the average because the examples ran out


def _shrink(meter: Meter, changes: list[str]) -> list[str]:
    """Delta debugging: a smallest mix that is still broken.

    It never assumes that changes act alone, so interactions need no special treatment.
    """
    parts = 2
    while len(changes) >= 2:
        size = max(1, len(changes) // parts)
        chunks = [changes[i : i + size] for i in range(0, len(changes), size)]
        smaller = next((c for c in chunks if meter.is_broken(c)), None)
        if smaller is not None:
            changes, parts = smaller, 2
            continue
        rest = None
        if len(chunks) > 2:
            for chunk in chunks:
                without = [c for c in changes if c not in chunk]
                if meter.is_broken(without):
                    rest = without
                    break
        if rest is not None:
            changes, parts = rest, max(parts - 1, 2)
        elif size == 1:
            break
        else:
            parts = min(len(changes), parts * 2)
    return changes


def find(
    evaluate: Evaluate,
    changes: list[str],
    examples: int,
    budget: int | None = None,
    batch: int = 20,
    share: float = 0.35,
    error: float = 0.01,
    seed: int = 0,
) -> Report:
    """``share`` is how much of the full drop a mix must cause to count as broken."""
    if len(set(changes)) != len(changes) or not changes:
        raise ValueError("give every change its own name")
    if not 0 < share < 1:
        raise ValueError("share must be between 0 and 1")
    meter = Meter(evaluate, examples, batch, error, budget, seed)
    blames: list[Blame] = []
    drop = 0.0
    try:
        # First make sure that there is something to find. This uses every example, and
        # both results are reused by the search.
        drop = meter.drop(changes, examples)
        meter.line = 0.0
        diffs = [
            a - b
            for a, b in zip(
                meter.scores((), examples), meter.scores(changes, examples), strict=True
            )
        ]
        spread = (sum((d - drop) ** 2 for d in diffs) / max(examples - 1, 1) / examples) ** 0.5
        if drop <= 2.33 * spread or drop <= 0:
            return Report("no regression", drop, calls=meter.calls)
        meter.line = drop * share
        left = list(changes)
        while left and meter.is_broken(left):
            mix = _shrink(meter, left)
            needed = len(mix) == 1 or all(
                not meter.is_broken([c for c in mix if c != one]) for one in mix
            )
            reading = meter.readings.get(frozenset(mix))
            blames.append(Blame(tuple(mix), reading.drop if reading else drop, needed))
            left = [c for c in left if c not in mix]
        fixed = not left or not meter.is_broken(left)
        status = "found" if blames else "unclear"
    except OutOfBudget:
        status, fixed, left = "out of budget", None, []
    return Report(
        status,
        drop,
        blames,
        tuple(left),
        fixed,
        meter.calls,
        sum(not r.sure for r in meter.readings.values()),
    )


def one_by_one(evaluate: Evaluate, changes: list[str], examples: int, share: float = 0.35):
    """The usual method: switch on each change alone, using every example."""
    meter = Meter(evaluate, examples)
    line = meter.drop(changes, examples) * share
    blamed = {(c,) for c in changes if meter.drop([c], examples) > line}
    return blamed, meter.calls


def try_everything(evaluate: Evaluate, changes: list[str], examples: int, share: float = 0.35):
    """Every combination. Reliable on many examples, and hopeless on many changes."""
    from itertools import combinations

    meter = Meter(evaluate, examples)
    line = meter.drop(changes, examples) * share
    blamed: set[tuple[str, ...]] = set()
    for size in range(1, len(changes) + 1):
        for mix in combinations(changes, size):
            if not any(set(b) <= set(mix) for b in blamed) and meter.drop(mix, examples) > line:
                blamed.add(mix)
            else:
                meter.drop(mix, examples)
    return blamed, meter.calls
