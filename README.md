<p align="center">
  <img src="docs/cover.svg" width="100%" alt="blamemix: Everything changed at once and it got worse. Which mix is to blame?">
</p>

<p align="center">
  <a href="https://github.com/chiragdhunna/blamemix/actions/workflows/ci.yml"><img src="https://github.com/chiragdhunna/blamemix/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/cost-free%2C%20runs%20locally-2e7d32" alt="Free, runs locally">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-444" alt="MIT license"></a>
</p>

<p align="center"><a href="#results">Results</a> &nbsp;·&nbsp; <a href="#quick-start">Quick start</a> &nbsp;·&nbsp; <a href="#use-it-on-your-system">Your system</a> &nbsp;·&nbsp; <a href="#how-it-works">How it works</a> &nbsp;·&nbsp; <a href="#limits">Limits</a></p>

A new model, a new prompt, a smaller context window and a longer history all ship together, and quality drops. You undo each change alone and nothing explains it, because the fault needs two of them at once.

**blamemix is like `git bisect` for AI systems.** It finds the smallest mix of changes that causes the drop, clears the others, and stops testing as soon as it is sure.

## Results

A simulated system with 7 changes, 400 examples, noisy scores and planted faults. Each fault type ran 60 times:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/results-dark.svg">
  <img src="docs/results-light.svg" width="100%" alt="For faults that need several changes, testing one by one was right in 0 of 180 runs, every combination in 180 and blamemix in 180. Average evaluations: one by one 3600, every combination 51200, blamemix 4183.">
</picture>

| Fault | One by one | Every combination | blamemix |
| --- | --- | --- | --- |
| One change | 60 of 60 | 60 of 60 | **60 of 60**, 1,924 evaluations |
| A pair | 0 of 60 | 60 of 60 | **60 of 60**, 4,709 evaluations |
| Three together | 0 of 60 | 60 of 60 | **60 of 60**, 6,356 evaluations |
| Two separate changes | 60 of 60 | 60 of 60 | **60 of 60**, 2,968 evaluations |
| A pair, hidden by an improvement | 0 of 60 | 60 of 60 | **60 of 60**, 4,959 evaluations |

Testing one by one always costs 3,600 evaluations here, and every combination costs 51,200. Full data: [`results/bench.json`](results/bench.json).

### On a real model

A small support bot runs on Qwen2.5 1.5B in Ollama. Six settings were changed at once, and it went from always remembering the customer's order number to never remembering it:

```text
BLAME  context_window + history
  together enough to lose 100.0% on the old system
  none of them does it with one of the others missing

Cleared: wording, temperature, answer_limit, question

420 evaluations
```

A smaller context window is fine with a short history, and a long history is fine with a large window. Together, the first message no longer fits, and that is where the order number was. The example was built to contain this trap, but the failure is real. Data: [`results/live-ollama.json`](results/live-ollama.json).

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Everything runs on your computer, and blamemix has no dependencies.

```sh
git clone https://github.com/chiragdhunna/blamemix.git
cd blamemix
uv sync
uv run blamemix bench --quick
```

With [Ollama](https://ollama.com) you can debug a real support bot that was "optimised" in six ways at once:

```sh
ollama pull qwen2.5:1.5b
uv run blamemix find examples/support_bot.toml
```

## Use it on your system

List what changed:

```toml
command = "python score.py"
examples = 200

[changes.context_window]
old = 4096
new = 1024

[changes.history]
old = 4
new = 24
```

Your script reads a request from standard input and prints one score between 0 and 1 for each example:

```text
in:   {"settings": {"context_window": 1024, "history": 4}, "examples": [17, 3, 42]}
out:  [1, 0, 1]
```

```sh
uv run blamemix find experiment.toml --budget 5000
```

It exits with 1 if it found a culprit, 0 if there is no clear regression and 3 if it could not finish.

## How it works

```mermaid
flowchart TD
    A[Old system against new system] --> B{Clear drop?}
    B -->|no| C[Nothing to blame]
    B -->|yes| D[Switch on half of the changes]
    D --> E{Still broken?}
    E -->|yes| F[Keep only that half]
    E -->|no| G[Try the other half,<br>then smaller pieces]
    F --> D
    G --> D
    D --> H[Smallest broken mix]
    H --> I[Set it aside and<br>search the rest]
```

- **Mixes are tested as mixes.** The search is delta debugging, which never assumes that changes act alone.
- **It stops early.** Each comparison uses the same examples for both sides and collects evidence with a betting test that stays valid however often you look. Obvious cases need few examples.
- **It looks for more than one culprit.** After finding a mix, it removes it and checks whether the rest is still broken.

## Limits

- A mix counts as broken when it causes at least 35% of the full drop. Many small faults of equal size can each stay below that line.
- If one change hides another's damage, the hidden fault can be missed when the two are always tested together.
- Scores must be between 0 and 1, and an example must mean the same thing in every run.
- The planted faults come from a simulator. Your system will be messier.

## Development

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

CI runs these checks on Linux and Windows with Python 3.11 and 3.13, then builds the package and runs it in a clean environment. Pushing a `v*` tag publishes a GitHub release.

## License

[MIT](LICENSE) © 2026 Chirag Dhunna
