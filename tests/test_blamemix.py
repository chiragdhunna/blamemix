import json
import random
import sys

import pytest

from blamemix.bench import CHANGES, FAULTS, system
from blamemix.cli import main
from blamemix.measure import Meter
from blamemix.search import find, one_by_one


def exact(*faults, size=0.5):
    """No noise: each fault breaks its own share of the examples."""

    def evaluate(mix, ids):
        return [
            0.0 if any(set(f) <= set(mix) and i % 4 == n for n, f in enumerate(faults)) else 1.0
            for i in ids
        ]

    return evaluate


def blamed(report):
    return {frozenset(b.mix) for b in report.blames}


@pytest.mark.parametrize(
    "faults",
    [[{"a"}], [{"b", "e"}], [{"a", "c", "f"}], [{"a"}, {"d"}], [{"a", "b"}, {"e", "f"}]],
)
def test_finds_exact_mixes(faults):
    report = find(exact(*faults), list("abcdef"), 400)
    assert report.status == "found"
    assert blamed(report) == {frozenset(f) for f in faults}
    assert all(b.needed for b in report.blames)
    assert report.fixed_without
    assert set(report.innocent) == set("abcdef") - set().union(*faults)


def test_no_regression():
    assert find(exact(), list("abc"), 200).status == "no regression"
    better = find(lambda mix, ids: [0.5 + 0.5 * bool(mix)] * len(ids), list("abc"), 200)
    assert better.status == "no regression"


def test_pure_noise_is_rarely_called_a_regression():
    def noise(seed):
        return lambda mix, ids: [
            float(random.Random(f"{seed}{sorted(mix)}{i}").random() < 0.8) for i in ids
        ]

    alarms = sum(find(noise(s), list("abcd"), 200).status != "no regression" for s in range(200))
    assert alarms <= 8  # one-sided 1% level


def test_budget_is_never_exceeded():
    asked = []

    def evaluate(mix, ids):
        asked.extend(ids)
        return exact({"b", "e"})(mix, ids)

    report = find(evaluate, list("abcdef"), 200, budget=500)
    assert report.status == "out of budget"
    assert len(asked) == report.calls <= 500


def test_results_are_reused():
    seen = set()

    def evaluate(mix, ids):
        for i in ids:
            assert (mix, i) not in seen
            seen.add((mix, i))
        return exact({"b", "e"})(mix, ids)

    assert find(evaluate, list("abcdef"), 200).status == "found"


@pytest.mark.parametrize("kind", ["a pair", "a pair, hidden by an improvement"])
def test_interactions_beat_one_by_one(kind):
    right = usual = 0
    for seed in range(8):
        evaluate, truth = system(kind, seed, 300)
        right += {tuple(sorted(b.mix)) for b in find(evaluate, CHANGES, 300).blames} == truth
        usual += one_by_one(evaluate, CHANGES, 300)[0] == truth
    assert right >= 7
    assert usual == 0


def test_early_stopping_keeps_its_error_rate():
    wrong = 0
    for seed in range(300):

        def evaluate(mix, ids, seed=seed):
            rate = 0.8 if not mix else 0.72  # a drop of 0.08, below the line of 0.1
            return [float(random.Random(f"{seed}{len(mix)}{i}").random() < rate) for i in ids]

        meter = Meter(evaluate, 1000, error=0.05)
        meter.line = 0.1
        meter.is_broken({"x"})
        reading = meter.readings[frozenset({"x"})]
        wrong += reading.broken and reading.sure
    assert wrong / 300 <= 0.05


@pytest.mark.parametrize(
    ("scores", "message"), [([2.0], "between 0 and 1"), ([1.0, 1.0], "asked for")]
)
def test_bad_scores_are_rejected(scores, message):
    with pytest.raises(ValueError, match=message):
        Meter(lambda mix, ids: scores, 1).scores((), 1)


def test_bad_settings_are_rejected():
    with pytest.raises(ValueError, match="own name"):
        find(exact(), ["a", "a"], 10)
    with pytest.raises(ValueError, match="share"):
        find(exact(), ["a"], 10, share=1)


def test_find_command(tmp_path, capsys):
    (tmp_path / "score.py").write_text(
        "import json, sys\n"
        "r = json.load(sys.stdin)\n"
        "s = r['settings']\n"
        "broken = s['window'] == 1 and s['history'] == 9\n"
        "print('loading...')\n"
        "print(json.dumps([0.2 if broken else 0.9 for _ in r['examples']]))\n"
    )
    toml = tmp_path / "e.toml"
    head = f"command = {json.dumps([sys.executable, 'score.py'])}\nexamples = 40\n"
    toml.write_text(
        head
        + "[changes.window]\nold = 4\nnew = 1\n[changes.history]\nold = 2\nnew = 9\n"
        + "[changes.color]\nold = 'red'\nnew = 'blue'\n"
    )
    out = tmp_path / "out.json"
    assert main(["find", str(toml), "--out", str(out)]) == 1
    text = capsys.readouterr().out
    assert "BLAME  window + history" in text
    assert "Cleared: color" in text
    assert json.loads(out.read_text())["blames"][0]["needed"]
    toml.write_text(head + "[changes.window]\nold = 4\n")
    assert main(["find", str(toml)]) == 2


def test_failing_command_is_a_clean_error(tmp_path, capsys):
    toml = tmp_path / "e.toml"
    command = json.dumps([sys.executable, "-c", "raise SystemExit('no model')"])
    toml.write_text(f"command = {command}\nexamples = 5\n[changes.a]\nold = 1\nnew = 2\n")
    assert main(["find", str(toml)]) == 2
    assert "no model" in capsys.readouterr().err


def test_every_fault_kind_has_enough_changes():
    assert all(sum(sizes) < len(CHANGES) for sizes in FAULTS.values())
