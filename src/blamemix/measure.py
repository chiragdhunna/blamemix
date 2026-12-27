"""Decide whether a mix of changes is broken, using as few evaluations as possible."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

Mix = frozenset[str]
# Given the changes that are switched on and some example numbers, return one score
# between 0 and 1 for each example.
Evaluate = Callable[[Mix, list[int]], list[float]]


class OutOfBudget(Exception):
    pass


@dataclass
class Reading:
    broken: bool
    sure: bool
    drop: float
    examples: int


@dataclass
class Meter:
    """Runs evaluations in batches, reuses results and stops as soon as it is sure.

    Each mix is compared with the old system on the same examples. Evidence is collected
    with two betting martingales, so looking after every batch does not inflate the error.
    """

    evaluate: Evaluate
    examples: int
    batch: int = 20
    error: float = 0.01
    budget: int | None = None
    seed: int = 0
    calls: int = 0
    readings: dict[Mix, Reading] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.examples < 1 or self.batch < 1 or not 0 < self.error < 1:
            raise ValueError("examples and batch must be positive, and error between 0 and 1")
        self.order = list(range(self.examples))
        random.Random(self.seed).shuffle(self.order)
        self._scores: dict[Mix, list[float]] = {}
        self.line = 0.0  # a mix counts as broken if it loses more than this

    def scores(self, mix: Iterable[str], count: int) -> list[float]:
        mix = frozenset(mix)
        have = self._scores.setdefault(mix, [])
        if len(have) < count:
            ids = self.order[len(have) : count]
            if self.budget is not None and self.calls + len(ids) > self.budget:
                raise OutOfBudget
            new = [float(s) for s in self.evaluate(mix, ids)]
            if len(new) != len(ids):
                raise ValueError(f"asked for {len(ids)} scores, got {len(new)}")
            if any(not 0 <= s <= 1 for s in new):
                raise ValueError("scores must be between 0 and 1")
            self.calls += len(ids)
            have += new
        return have[:count]

    def drop(self, mix: Iterable[str], count: int) -> float:
        old, new = self.scores((), count), self.scores(mix, count)
        return sum(a - b for a, b in zip(old, new, strict=True)) / count

    def is_broken(self, mix: Iterable[str]) -> bool:
        mix = frozenset(mix)
        if mix not in self.readings:
            self.readings[mix] = self._read(mix) if mix else Reading(False, True, 0.0, 0)
        return self.readings[mix].broken

    def _read(self, mix: Mix) -> Reading:
        above = below = 0.0  # log evidence that the drop is above or below the line
        total = squares = 0.0
        done = 0
        goal = math.log(1 / self.error)
        while done < self.examples:
            count = min(done + self.batch, self.examples)
            old, new = self.scores((), count), self.scores(mix, count)
            for a, b in zip(old[done:], new[done:], strict=True):
                x = (a - b) - self.line  # in [-1 - line, 1 - line]
                # The stake uses past examples only, which keeps the bets fair.
                spread = (squares + 0.25) / (done + 1)
                stake = min(0.5, abs(self.line) / max(spread, 1e-9), 0.9 / (1 + abs(self.line)))
                above += math.log1p(stake * x)
                below += math.log1p(-stake * x)
                total += x + self.line
                squares += x * x
            done = count
            if max(above, below) >= goal:
                return Reading(above > below, True, total / done, done)
        return Reading(total / done > self.line, False, total / done, done)
