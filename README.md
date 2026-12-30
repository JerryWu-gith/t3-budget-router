# T3 Code Dynamic Budget Router

**[English](README.md) | [简体中文](README.zh-CN.md)**

`MIT + NO CLAUDE (MITNC-1.0)` · `Python 3.9+ Zero-Dependency` · `T3 Code (Codex + Antigravity)`

A lightweight, quota-aware dynamic router and context firewall for developers running **ChatGPT Plus (Codex)** + **Google AI Pro (Antigravity)** side by side in [T3 Code](https://github.com/pingdotgg/t3code).

No specialist roleplay theater. No bloated always-on MCP schemas. Just one small stdlib script (`budget.py`), a progressive-disclosure skill (`SKILL.md`), and a single JSON config (`models.json`) that turns two ~\$20/mo subscriptions into 4–5 hours of steady coding per 5-hour window while keeping your main thread's KV cache hot.

---

## Why This Exists

Pairing **ChatGPT Plus** and **Google AI Pro** (~\$40/mo total instead of \$200/mo plans) is one of the highest-leverage setups for solo builders and students—yet most people still burn through their 5-hour Codex window in ~1 hour. The problem usually isn't how much code you write; it's **three hidden quota killers**:

1. **Whole-session `High` reasoning tax**: Running `GPT-6.3 Astra (High)` as your main session means every mechanical tool call (`rg`, directory listing, reading boilerplate, checking test logs—often 150–200 steps per session) burns hidden `High` reasoning tokens when only 1–2 architectural decisions actually needed `High`.
2. **Mid-turn cross-provider switching (KV cache wipeout & broken streams)**: OpenAI and Google server-side KV caches are physically incompatible. Switching a thread mid-turn interrupts active event streams, and ping-ponging between providers forces expensive cold transcript re-prefills.
3. **Specialist roleplay theater**: Fixed multi-agent setups where `PM`, `Architect`, and `Reviewer` personas constantly debate each other pollute your main context window and drain both subscription pools at once.

### Real-World Numbers (Verified on Live Sessions)

| Metric | Observed Result |
| :--- | :--- |
| **Main-thread KV cache hit rate** | **`96.9%`** (`2,051,429` cached / `2,116,311` input tokens over a 52-min multi-repo session) |
| **Dual-provider quota lookup latency** | **`~0.28s`** cold via single-call `t3 usage limits` (automatic fallback to `agy usage --json` only when stale `>15m`) |
| **Noisy scout containment** | Two `Gemini Helium (Medium)` leaves ran **26+ file reads & greps**, returning only **20 & 26 lines** of `file:line` pointers |
| **Idle schema overhead** | **`0` MCP tool tokens** (plain Python script, invoked on demand before heavy tasks only) |

---

## Architecture

Instead of locking your main thread to one model forever or switching wildly mid-turn, `budget-router` keeps **Codex `GPT-6.3 Astra (Medium)`** as your warm-cache main driver, dispatches disposable subagents via T3 Code's native `delegate_task`, and delegates main-model failover/failback to a **post-turn detached switcher** that waits until your turn settles before calling `t3 thread configure`.

```mermaid
flowchart TD
    U["User Prompt"] --> T3["T3 Code ($T3CODE_THREAD_ID)"]
    T3 --> M1["Primary Main: GPT-6.3 Astra (Medium)"]
    T3 -.->|"Post-Turn Detached Switcher (Red / Reset)"| M2["Fallback Main: Gemini Neon (Medium)"]
    M1 <-->|"Only when turn is idle/completed"| M2

    M1 -->|"Small edit (<30 lines) / warm context"| T0["T0: Inline (Zero Cold-Start Tax)"]
    M1 -->|"Heavy / unfamiliar / noisy task"| B["budget.py (~0.28s stdlib)"]
    M2 -->|"Heavy / unfamiliar / noisy task"| B

    B --> L1["t3 usage limits (Codex + Antigravity 5h & Weekly)"]
    B --> L2["Fallback: agy usage --json (if stale > 15m)"]
    B --> L3["t3 thread show (provider, msg count, is_subagent)"]

    B --> T1a["T1a: Context Firewall (Gemini Helium Medium)<br/>Repo search / test loops -> returns <40 lines"]
    B --> T1b["T1b: Surgical Deep Reasoning<br/>Green: 6.3 Astra (High) | Yellow/Red: Carbon (High)"]
    B --> T2["T2: Isolated Module Worker<br/>Green: 6.3 Astra (Medium) | Yellow/Red: Neon (Medium)"]
```

### 4-State Dynamic Topology

| State | When Triggered | Target Model | Why It Saves Quota |
| :--- | :--- | :--- | :--- |
| **`T0` Inline** | Q&A, `<30`-line edits on warm-cache files | Current Main (`6.3 Astra Medium`) | Zero script call, zero cold-start tax, ~97% KV cache reuse |
| **`T1a` Context Firewall** | Repo-wide search, reading `>4` unfamiliar files, verbose test/build-fix loops | `Gemini Helium (Medium)` | Absorbs 30k+ noise tokens in a disposable leaf; returns `<40` lines + `file:line` pointers |
| **`T1b` Deep Oracle** | Hard architecture design, concurrency trade-offs, subtle multi-layer bugs | Green: `GPT-6.3 Astra (High)`<br/>Yellow/Red: `Gemini Carbon (High)` | Decouples `High` reasoning from 150+ mechanical tool steps into one bounded call |
| **`T2` Isolated Worker** | Self-contained submodule or parallel task (optional `isolation: "worktree"`) | Green: `GPT-6.3 Astra (Medium)`<br/>Yellow/Red: `Gemini Neon (Medium)` | Shifts implementation load to Google AI Pro whenever Codex heats up |
| **`T3` Main Switch / Failback** | Codex hits Red zone, or Codex resets back to Green (`>=65%`) | Short session: auto-switch post-turn<br/>Long session: 3-way bracketed advice | Zero mid-stream crashes; avoids leaving you stuck on a fallback model after reset |

### 5-Hour Rate Valve vs. 7-Day Weekly Tank

A 5-hour quota window is a short-term rate limiter sitting on top of a finite 7-day **weekly limit**—every token spent in a 5-hour window counts toward your weekly tank as well. `budget-router` tracks both windows together via combined burn-rate pressure:

```text
pressure_5h     = used_5h_fraction / max(0.10, elapsed_5h_fraction)
pressure_weekly = used_weekly_fraction / max(0.10, elapsed_weekly_fraction)
effective_p     = max(pressure_5h, 0.95 * pressure_weekly)   # when weekly used >= 30%
```

- **Green**: Codex `6.3 Astra (Medium)` main + single-turn `6.3 Astra (High)` oracle + `Gemini Helium (Medium)` scouts.
- **Yellow**: Main **stays** on `6.3 Astra (Medium)` to preserve KV cache, while `T1b`/`T2` offload to Antigravity—**only if** Antigravity is Green or its combined 5h/weekly pressure is `<=` Codex's (preventing weekly tank burnouts).
- **Red**: If Codex drops to `<=12%` with `>25m` until reset (or `<=5%` anytime), a detached background process waits for the active turn to settle (`idle`/`completed`) and switches threads `<=36` messages to `Gemini Neon (Medium)`.
- **Reset Auto-Failback**: Once Codex crosses `resetsAt` (stale pre-reset cache readings are automatically treated as `100%` fresh!), short fallback threads (`<=24` msgs) auto-switch back to `6.3 Astra (Medium)` post-turn. Long fallback threads (`>24` msgs) receive **one contextual bracketed recommendation** tailored to the task phase:
  - *Wrapping up / minor polish*: stay on the current warm model and finish cleanly.
  - *Starting a new module*: emit a 10-line handoff summary and open a fresh `6.3 Astra (Medium)` thread.
  - *History-entangled hard bug*: switch directly to `6.3 Astra (Medium)` in the top picker (`<1%` text prefill cost).

---

## Quick Start

### Prerequisites

- macOS or Linux with **Python 3.9+** (zero third-party packages required)
- [T3 Code](https://github.com/pingdotgg/t3code) with `t3` CLI on `PATH`
- **Codex** (ChatGPT Plus) and **Antigravity** (`agy` CLI v1.6+, Google AI Pro) configured in T3 Code

### 1-Command Full Install (Recommended)

```bash
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
~/.agents/skills/budget-router/install.sh --all
```

What `--all` does (safely & idempotently):
1. Symlinks the skill into `~/.codex/skills/budget-router` and `~/.gemini/config/skills/budget-router`.
2. Inserts a fenced `<!-- BEGIN T3-BUDGET-ROUTER --> ... <!-- END T3-BUDGET-ROUTER -->` rule block into `~/.codex/AGENTS.md` and `~/.gemini/GEMINI.md` (and `~/.gemini/config/rules/t3-budget-router.md`) **without overwriting your existing rules**, and links them into existing T3 Antigravity profiles.
3. Merges `defaultModelSelection` (`gpt-6.3-astra` `medium`), `fallbackModelSelection` (`gemini-4-neon-medium`), favorites, and `usageAccess: "allowed"` into `~/.t3/userdata/settings.json` *(creates a one-time `.pre-budget-router.bak` backup)*.
4. Changes top-level `model_reasoning_effort` from `"high"` to `"medium"` in `~/.codex/config.toml` *(creates a one-time `.pre-budget-router.bak` backup)*.

### Granular Flags & Clean Uninstall

```bash
# Skills + fenced global rules only (leave T3 and Codex configs untouched)
~/.agents/skills/budget-router/install.sh

# Opt-in config helpers
~/.agents/skills/budget-router/install.sh --with-t3-settings
~/.agents/skills/budget-router/install.sh --with-codex-medium

# Clean uninstall (preserves your other AGENTS.md / GEMINI.md rules and settings)
~/.agents/skills/budget-router/install.sh --uninstall
```

### Verify Your Setup

```bash
python3 ~/.agents/skills/budget-router/budget.py
```

You should see JSON output in `~0.2–0.3s` containing `codex_zone`, `antigravity_zone`, `recommended_targets`, and `main_switch`. Pass `--refresh` to bypass T3's snapshot cache and force a live `agy usage --json` read.

---

## Customization & Safety Guards

- **Models & Thresholds**: Edit [`models.json`](models.json) to swap preferred models (e.g., use `gemini-4-carbon-medium` as fallback main, or adjust `yellow_used_pct`, `weekly_yellow_used_pct`, `auto_failback_max_messages`). Changes apply immediately with no restart.
- **T3-Only Scope Guard**: The global rule checks `T3CODE_THREAD_ID`—standalone `codex` or `agy` CLI/App sessions outside T3 Code are completely unaffected.
- **No Recursive Subagents**: `budget.py` inspects `is_subagent` and `SKILL.md` explicitly instructs delegated child tasks never to invoke `budget.py`, switch threads, or spawn nested children.
- **Zero-Secret Footprint**: Runtime caches and switch audit logs live in `.state/` (git-ignored).

## Repository Layout

```text
t3-budget-router/
├── SKILL.md                           # Progressive-disclosure delegation runbook
├── budget.py                          # Single-call quota reader + pressure router + post-turn switcher
├── models.json                        # Role-to-model mapping and zone thresholds
├── install.sh                         # Non-destructive cross-platform installer / uninstaller
├── templates/
│   ├── t3-global-rule.md              # T3CODE_THREAD_ID-scoped global activation rule
│   └── t3-settings.example.json       # Reference T3 Code settings.json snippet
├── README.md                          # English documentation
├── README.zh-CN.md                    # 中文文档
└── LICENSE                            # MIT + NO CLAUDE License (MITNC-1.0)
```

## License

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
