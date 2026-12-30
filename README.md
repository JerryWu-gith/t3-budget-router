# T3 Code Budget Router

**English** · [简体中文](README.zh-CN.md) · [MITNC-1.0](LICENSE)

### When ChatGPT Plus isn't enough and ChatGPT Pro is too expensive.

**Maximize coding efficiency across ChatGPT Plus and Google AI Pro.**

A lightweight, quota-aware routing layer for [T3 Code](https://github.com/pingdotgg/t3code). It uses the **Orchestrator–Worker** pattern to reduce token overhead and keep coding sessions going longer on a limited budget.

## Motivation

Running out of ChatGPT Plus quota halfway through a refactor can bring work to a halt. For developers with an AI coding budget of **around $40 a month**, adding Google AI Pro to ChatGPT Plus can be a practical alternative to upgrading to ChatGPT Pro.

Both subscriptions have limits. One can run out while the other sits idle. Switching manually can mean explaining the same codebase twice, while keeping multiple agents active can waste tokens on repeated reads and coordination.

T3 Code Budget Router aims to keep work moving throughout the five-hour quota window by making better use of both subscriptions.

- **Keep context warm.** Let the main thread reason, plan and edit files it already knows.
- **Isolate noisy work.** Give a temporary task only the relevant paths and constraints. Bring back file references and findings instead of entire search results or test logs.
- **Use subscriptions first.** Choose a lightweight model from either subscription before considering a paid API. The router runs on demand with no always-on service.

## Architecture

```mermaid
flowchart TD
    U([User request]) --> M["One main thread<br/>Astra Medium ⇄ Neon High"]
    M -->|Warm context| I[Inline work]
    M -->|Route on demand| B["budget.py<br/>5h + weekly quotas"]
    M -.->|Between turns| S[Handoff check]
    B -->|Subscription| E["Temporary tasks<br/>Helium or Luna"]
    B -.->|Optional fallback| K["Kimi Flash<br/>Approved excerpts"]
```

Astra Medium is the default. When Codex turns red and Gemini is available, the router schedules a handoff to Neon High. It waits for the turn to settle and rechecks the thread and quotas. It normally returns to Astra when Codex is green with at least 65% left. If Gemini turns red, it can return sooner. Long threads get handoff advice to avoid an expensive context reload.

## Execution and routing

**Inline** is the default. Compare the cost of briefing a new task, rereading files and checking the result with doing the work directly. Use **one temporary task** when isolation pays off. Run **parallel tasks** only when the work is independent and faster that way. The usual limit is two, rising to three when both pools are green with no reserve or forecast warning.

Once the main thread decides to delegate, the router selects a target. This decision leaves the main model in place.

```mermaid
flowchart TD
    T([Task to delegate]) --> Q{Usable pools?}
    Q -->|One| O["Codex · Luna<br/>Gemini · Helium"]
    Q -->|Both| Z{Quota zones?}
    Q -->|None| N["Try local work<br/>Optional Kimi fallback"]
    Z -->|Both green| G["Prefer Helium<br/>Luna if reserve applies"]
    Z -->|Green and yellow| Y["Use the green pool"]
    Z -->|Both yellow| P["Lower pressure wins<br/>Helium on ties"]
```

Red, unknown and explicitly excluded providers are skipped. With both pools green, Luna takes over temporary work if Gemini has at most 25% of its five-hour allowance or 20% of its weekly allowance left. The optional Kimi API is disabled by default.

## How quota zones work

Each subscription has a five-hour window and a weekly window. A pressure of 1 means usage is keeping pace with elapsed time. The 10% floor limits early spikes in a new window.

```text
Window pressure = fraction used / max(fraction of time elapsed, 10%)
Effective pressure when weekly usage < 30%  = five-hour pressure
Effective pressure when weekly usage ≥ 30%  = max(five-hour pressure, 0.95 × weekly pressure)
```

The first matching row wins. A subscription without reliable quota data is marked unknown and skipped.

| Zone | Default conditions |
|---|---|
| 🔴 Red | Five-hour remaining ≤ 5%, or ≤ 12% with more than 25 minutes to reset, or weekly remaining ≤ 8% |
| 🟡 Yellow | Effective pressure ≥ 1.15 or five-hour usage ≥ 55% |
| 🟢 Green | No earlier condition matched |

For example, using 30% of a five-hour allowance in the first hour gives `30% / 20% = 1.5`. This triggers yellow even with 70% remaining. If Gemini is yellow and Codex is green, Luna handles temporary work while the main model stays in place.

## What isolation saves

In one [recorded development session](https://github.com/JerryWu-gith/t3-budget-router/blob/62d6152/README.md), two temporary tasks performed at least 26 searches and reads. The main thread received reports of 20 and 26 lines. Cached input accounted for 96.9% of the main thread’s input tokens. This single sample measures context reuse, not the number of hours a subscription will last.

## Quick start

Use macOS or Linux with Python 3.9+ and configure Codex and Antigravity in T3 Code. Make sure the `t3` and `agy` commands are available.

```sh
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --with-t3-settings
```

The installer updates managed instructions and merges T3 model selections, favorites and usage access. Run `./install.sh` for rules and skill links only. Start a new T3 thread to load the rules.

[Models and thresholds](models.json) · [Routing logic](budget.py) · [Execution rules](SKILL.md) · [Install and uninstall](install.sh)
