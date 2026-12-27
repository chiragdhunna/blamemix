"""Planted faults in a simulated AI system with noisy scores."""

from __future__ import annotations

import random
from concurrent.futures import ProcessPoolExecutor

from blamemix.search import find, one_by_one, try_everything

CHANGES = ["model", "prompt", "retriever", "chunking", "quantization", "template", "tools"]
FAULTS = {
    "one change": [1],
    "a pair": [2],
    "three together": [3],
    "two separate changes": [1, 1],
    "a pair, hidden by an improvement": [2],
}


def system(kind: str, seed: int, examples: int, drop: float = 0.2):
    """Scores are 0 or 1. The fault, and which examples it hits, depend on the seed."""
    rng = random.Random(f"{kind}:{seed}")
    names = CHANGES.copy()
    rng.shuffle(names)
    faults, at = [], 0
    for size in FAULTS[kind]:
        faults.append(frozenset(names[at : at + size]))
        at += size
    helper = names[at] if "improvement" in kind else None
    hard = [rng.random() for _ in range(examples)]
    hit = [[rng.random() < drop / 0.85 for _ in range(examples)] for _ in faults]

    def evaluate(mix, ids):
        out = []
        for i in ids:
            limit = 0.85 + (0.05 if helper in mix else 0)
            ok = hard[i] < limit
            if any(f <= mix and h[i] for f, h in zip(faults, hit, strict=True)):
                ok = False
            # Sampling noise: any answer flips now and then, differently for each mix.
            if random.Random(f"{seed}:{sorted(mix)}:{i}").random() < 0.05:
                ok = not ok
            out.append(float(ok))
        return out

    return evaluate, {tuple(sorted(f)) for f in faults}


def _one(job: tuple[str, int, int]) -> dict:
    kind, seed, examples = job
    evaluate, truth = system(kind, seed, examples)
    report = find(evaluate, CHANGES, examples, seed=seed)
    mine = {tuple(sorted(b.mix)) for b in report.blames}
    usual, usual_calls = one_by_one(evaluate, CHANGES, examples)
    full, full_calls = try_everything(evaluate, CHANGES, examples)
    return {
        "kind": kind,
        "blamemix": (mine == truth, report.calls),
        "one by one": (usual == truth, usual_calls),
        "every combination": ({tuple(sorted(b)) for b in full} == truth, full_calls),
    }


def run_bench(repeats: int = 100, examples: int = 400, workers: int | None = 4) -> dict:
    jobs = [(kind, seed, examples) for kind in FAULTS for seed in range(1000, 1000 + repeats)]
    if workers == 1:
        rows = list(map(_one, jobs))
    else:
        with ProcessPoolExecutor(workers) as pool:
            rows = list(pool.map(_one, jobs, chunksize=5))
    out: dict = {"changes": len(CHANGES), "examples": examples, "repeats": repeats, "faults": {}}
    for kind in FAULTS:
        mine = [r for r in rows if r["kind"] == kind]
        out["faults"][kind] = {
            method: {
                "right": sum(r[method][0] for r in mine),
                "mean_calls": round(sum(r[method][1] for r in mine) / len(mine)),
            }
            for method in ("blamemix", "one by one", "every combination")
        }
    return out
