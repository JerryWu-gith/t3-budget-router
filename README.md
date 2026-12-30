# T3 Code Budget Router

**English** · [简体中文](README.zh-CN.md) · [MITNC-1.0](LICENSE)

Route work across subscriptions in [T3 Code](https://github.com/pingdotgg/t3code). One main thread keeps the conversation context. Temporary tasks can search a repository or run a noisy test loop and return just the evidence, keeping repeated reads and raw logs out of the main thread.

<p align="center">
  <img src="docs/architecture.svg" width="46%" alt="System architecture with one main thread, two subscriptions and an optional API fallback">
  <img src="docs/decision.svg" width="46%" alt="Execution decision between inline work, one temporary task and parallel tasks">
</p>

## Execution and handoff

- **Inline by default.** The main thread handles reasoning, architecture and verification. Reuse context that is already available.
- **Delegate on demand.** Isolate work when it saves context or time. Run independent tasks in parallel, usually up to two and up to three with ample quota. Discard temporary context after use.
- **Switch between turns.** The script rechecks quota and thread state before switching from Astra Medium to Neon High when Codex is red and Gemini is available. It normally switches back when Codex is green with at least 65% remaining. Long threads receive handoff advice.

## How quota zones work

Each subscription has a five-hour window and a weekly window. A pressure of 1 means usage is keeping pace with elapsed time. The 10% floor limits early spikes in a new window.

```text
Window pressure = fraction used / max(fraction of time elapsed, 10%)
Effective pressure when weekly usage < 30%  = five-hour pressure
Effective pressure when weekly usage ≥ 30%  = max(five-hour pressure, 0.95 × weekly pressure)
```

The first matching row wins. A subscription without reliable quota data is marked unknown and skipped.

| Zone | Default conditions | Temporary task selection |
|---|---|---|
| 🔴 Red | Five-hour remaining ≤ 5%, or ≤ 12% with more than 25 minutes to reset, or weekly remaining ≤ 8% | Skip this subscription |
| 🟡 Yellow | Effective pressure ≥ 1.15 or five-hour usage ≥ 55% | Prefer a green pool. If both are yellow, choose the lower pressure. Helium wins ties |
| 🟢 Green | No earlier condition matched | If both are green, prefer Helium. Use Luna when Gemini has ≤ 25% left in the short window or ≤ 20% left this week |

For example, using 30% of a five-hour allowance in the first hour gives `30% / 20% = 1.5`. This triggers yellow even with 70% remaining. If Gemini is yellow and Codex is green, Luna handles temporary work while the main model stays in place.

When neither subscription is usable, try local work first. The optional Kimi API can analyze approved excerpts and is disabled by default.

## Quick start

Use macOS or Linux with Python 3.9+ and configure Codex and Antigravity in T3 Code. Make sure the `t3` and `agy` commands are available.

```sh
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --with-t3-settings
```

The installer updates managed instructions and merges T3 model selections, favorites and usage access. Run `./install.sh` for rules and skill links only. Start a new T3 thread to load the rules.

[Models and thresholds](models.json) · [Routing logic](budget.py) · [Execution rules](SKILL.md) · [Install and uninstall](install.sh)
