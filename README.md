# T3 Code Dynamic Budget Router

**[English](README.md) | [简体中文](README.zh-CN.md)**

`MIT + NO CLAUDE (MITNC-1.0)` · `Python 3.9+ Stdlib Only` · `T3 Code`

A lightweight, model-agnostic quota router and ephemeral context isolation layer for dual-subscription workflows (e.g., **ChatGPT Plus / Codex** + **Google AI Pro / Antigravity**) orchestrated through [T3 Code](https://github.com/pingdotgg/t3code).

The system replaces static, conversational multi-agent teams and always-on MCP schemas with three minimal components (`budget.py`, `SKILL.md`, and `models.json`). All concrete model identifiers are isolated inside `models.json` as a single source of truth so model upgrades require editing a single configuration entry rather than code, rules, or documentation.

---

## 1. Motivation & Design Constraints

Running a single entry-tier subscription for sustained coding sessions commonly exhausts rolling 5-hour rate limits long before the window resets. Three structural inefficiencies drive this consumption:

1. **Uniform High-Effort Reasoning Overhead**: Executing an entire interactive session at maximum reasoning effort applies deep-thinking token overhead to mechanical tool-call steps (repository searches, directory listings, routine edits, log checks) that constitute the majority of turns.
2. **Mid-Turn Cross-Provider Switching Costs**: Server-side KV caches are incompatible across providers. Reconfiguring a thread while a turn is streaming interrupts active event streams, and frequent provider oscillation forces repeated cold transcript prefills.
3. **Persistent Multi-Agent Context Pollution**: Fixed multi-persona orchestration loops accumulate inter-agent dialogue inside the primary context window, accelerating token consumption across both quotas without improving signal density.

### Design Objectives

- **Prompt Cache Locality**: Anchor the primary session on a balanced reasoning tier and keep warm-context edits inline.
- **Reasoning Effort Decoupling**: Isolate high-effort architectural reasoning into single-turn delegated calls rather than elevating the entire session.
- **Ephemeral Context Isolation**: Offload high-noise exploration and verbose test loops into disposable leaf subagents with strict output caps (`<40` lines).
- **Zero Idle Schema Footprint**: Run quota routing as an on-demand standard-library CLI script rather than registering a persistent MCP server.
- **Single-Source Role Abstraction**: Reference logical roles everywhere in code, skills, rules, and architecture docs; bind concrete models solely in `models.json`.

### Observed Baseline

Measured on a 52-minute multi-repository engineering session inside T3 Code:

| Metric | Observed Value |
| :--- | :--- |
| **Main-thread prompt cache hit rate** | **`96.9%`** (`2,051,429` cached / `2,116,311` total input tokens) |
| **Dual-provider quota lookup latency** | **`~0.28s`** cold via single-call `t3 usage limits` (automatic fallback to `agy usage --json` when stale `>15m`) |
| **Context isolation compression** | Two ephemeral scout tasks executed **26+ searches/reads** and returned **20 and 26 lines** of `file:line` pointers |
| **Persistent MCP tool schema overhead** | **`0` tokens** |

---

## 2. Architecture

`budget-router` treats providers and models strictly through logical roles (`Primary Main`, `Fallback Main`, `Fast Scout Worker`, `Deep-Reasoning Worker`, `Isolated Implementation Worker`). Cross-provider main-model transitions are executed exclusively by a detached post-turn switcher after the active turn reaches a settled state (`idle` / `completed`).

```mermaid
flowchart TD
    U["User Request"] --> T3["T3 Code ($T3CODE_THREAD_ID)"]
    T3 --> M1["Primary Main (balanced tier)"]
    T3 -.->|"Post-Turn Detached Switcher"| M2["Fallback Main (balanced tier)"]
    M1 <-->|"Only when turn is idle/completed"| M2

    M1 -->|"Small edit (<30 lines) / warm cache"| T0["T0: Inline Execution"]
    M1 -->|"Heavy / unfamiliar / noisy task"| B["budget.py (~0.28s stdlib)"]
    M2 -->|"Heavy / unfamiliar / noisy task"| B

    B --> L1["t3 usage limits (primary + secondary)"]
    B --> L2["Fallback: agy usage --json (stale >15m)"]
    B --> L3["t3 thread show (provider, length, is_subagent)"]

    B --> T1a["T1a: Fast Scout Worker (output cap <40 lines)"]
    B --> T1b["T1b: Deep-Reasoning Worker (single-turn high effort)"]
    B --> T2["T2: Isolated Implementation Worker (optional worktree)"]
```

### Dynamic Execution Topologies

| Topology | Trigger Condition | Assigned Logical Role | Efficiency Mechanism |
| :--- | :--- | :--- | :--- |
| **`T0` Inline** | Direct Q&A, `<30`-line edits on files already in context | Active Main Thread | Skips `budget.py` and delegation; maximizes KV cache reuse |
| **`T1a` Context Isolation** | Repo-wide search, reading `>4` unfamiliar files, verbose test/build loops | `scout_or_dirty_loop` | Absorbs raw search and log volume outside Main; enforces `<40`-line `file:line` report |
| **`T1b` Deep Reasoning** | Architecture trade-offs, concurrency design, multi-layer root-cause analysis | `deep_architecture` | Executes one bounded high-effort call instead of running the full tool loop at high effort |
| **`T2` Isolated Worker** | Self-contained module or parallel slice (optional `isolation: "worktree"`) | `isolated_implementation` | Shifts bounded implementation work to the lower-pressure quota pool |
| **`T3` Main Reconfiguration** | Primary pool in Red zone, or reset recovery to Green (`>=65%`) | `fallback_main` / `primary_main` | Post-turn detached reconfiguration for short threads; phase-aware advice for long threads |

---

## 3. Dual-Window Burn-Rate Control

Each subscription enforces both a short-term **5-hour rate window** and a **7-day weekly quota envelope**. `budget.py` evaluates both jointly so short-term offloading does not prematurely exhaust the weekly pool:

```text
pressure_5h     = used_5h_fraction / max(0.10, elapsed_5h_fraction)
pressure_weekly = used_weekly_fraction / max(0.10, elapsed_weekly_fraction)
effective_p     = max(pressure_5h, 0.95 * pressure_weekly)   # when weekly used >= 30%
```

### Zone State Machine

- **Green**: Primary Main handles inline work; `T1b` routes to the primary high-effort role; `T1a` routes to the fast scout role.
- **Yellow**: Main remains on the primary provider to preserve prompt cache locality. `T1b` and `T2` offload to the secondary provider only when the secondary pool is Green or exhibits lower/equal combined `effective_p`.
- **Red**: When primary 5h remaining drops to `<=12%` with `>25m` until reset (or `<=5%` at any time), a detached background process (`start_new_session=True`) polls `t3 thread show --messages 0 --json` until the turn settles, then calls `t3 thread configure` for threads with `<=36` sampled messages. Longer threads receive a handoff recommendation instead of forcing a large cold prefill.
- **Reset Recovery (Failback)**: Cached pre-reset snapshots with `now >= resetsAt` are automatically normalized to `100%` available. When a fallback session detects that the primary pool has returned to Green (`>=65%` remaining):
  - Threads with `<=24` sampled messages are automatically switched back to `primary_main` after the turn settles.
  - Threads with `>24` sampled messages receive a single phase-specific bracketed recommendation (stay for final wrap-up, generate a 10-line summary for a new thread, or switch in place for history-coupled debugging).

---

## 4. Deployment

### Prerequisites

- macOS or Linux with **Python 3.9+** (standard library only)
- [T3 Code](https://github.com/pingdotgg/t3code) with `t3` available on `PATH`
- **Codex** and **Antigravity** (`agy` CLI v1.6+) configured inside T3 Code

### Full Installation (Idempotent)

```bash
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
~/.agents/skills/budget-router/install.sh --all
```

`install.sh --all` performs the following non-destructive steps:
1. Symlinks the skill directory to `~/.codex/skills/budget-router` and `~/.gemini/config/skills/budget-router`.
2. Upserts a fenced rule block (`<!-- BEGIN T3-BUDGET-ROUTER --> ... <!-- END T3-BUDGET-ROUTER -->`) into `~/.codex/AGENTS.md` and `~/.gemini/GEMINI.md` without modifying existing rules, writes `~/.gemini/config/rules/t3-budget-router.md`, and symlinks rules into existing T3 Antigravity profiles.
3. Reads `models.json` and merges `defaultModelSelection`, `fallbackModelSelection`, role favorites, and `usageAccess: "allowed"` into `~/.t3/userdata/settings.json` *(creates a one-time `.pre-budget-router.bak` backup)*.
4. Updates top-level `model_reasoning_effort` from `"high"` to `"medium"` in `~/.codex/config.toml` *(creates a one-time `.pre-budget-router.bak` backup)*.

### Selective Install & Uninstall

```bash
# Install skill symlinks and fenced global rules only
~/.agents/skills/budget-router/install.sh

# Optional config helpers
~/.agents/skills/budget-router/install.sh --with-t3-settings
~/.agents/skills/budget-router/install.sh --with-codex-medium

# Clean uninstall (retains unrelated AGENTS.md / GEMINI.md rules and T3 settings)
~/.agents/skills/budget-router/install.sh --uninstall
```

### Verification

```bash
python3 ~/.agents/skills/budget-router/budget.py
```

Expected output is a JSON document (typically returned in `0.2–0.3s`) containing `codex_zone`, `antigravity_zone`, `recommended_targets`, and `main_switch`. Pass `--refresh` to bypass T3's cached snapshot and query `agy usage --json` directly.

---

## 5. Configuration & Model Lifecycle

### Single-Source Model Upgrades

`models.json` is the **sole file** that binds concrete provider/model identifiers to logical roles. `budget.py`, `SKILL.md`, the global rules, and `install.sh` contain no hardcoded model versions.

When a newer model generation is released:
1. Update the corresponding role entry (`provider`, `model`, `options`, `label`) in [`models.json`](models.json).
2. If `primary_main` or `fallback_main` changed, re-run `~/.agents/skills/budget-router/install.sh --with-t3-settings` to synchronize T3 Code defaults and favorites.

No edits to `budget.py`, `SKILL.md`, global rule files, or architecture documentation are required.

### Default Role Profile (`models.json`)

The reference configuration ships with the following baseline mapping (subject to change as newer models release):

| Logical Role Key | Purpose | Baseline Provider / Model | Options |
| :--- | :--- | :--- | :--- |
| `primary_main` | Default balanced main driver | `codex` / `gpt-6.3-astra` | `reasoningEffort: "medium"` |
| `fallback_main` | Fallback main & `T2` offload worker | `antigravity` / `gemini-4-neon-medium` | — |
| `deep_reasoning_primary` | `T1b` single-turn oracle (primary pool) | `codex` / `gpt-6.3-astra` | `reasoningEffort: "high"` |
| `deep_reasoning_offload` | `T1b` single-turn oracle (secondary pool) | `antigravity` / `gemini-4-carbon-high` | — |
| `fast_scout_offload` | `T1a` ephemeral scout & test-loop worker | `antigravity` / `gemini-helium-medium` | — |
| `fast_scout_codex` | `T1a` fallback when secondary pool is Red | `codex` / `gpt-6-luna` | — |

Key scheduling thresholds under `policy` in [`models.json`](models.json): `yellow_pressure_threshold` (`1.15`), `yellow_used_pct` (`55.0`), `weekly_yellow_used_pct` (`30.0`), `weekly_pressure_weight` (`0.95`), `red_remaining_pct` (`12.0`), `t3_agy_max_stale_secs` (`900.0`), `auto_failback_max_messages` (`24`), and `auto_failover_max_messages` (`36`).

---

## 6. Safety Guards & Layout

- **T3-Only Scope Guard**: Activation rules check `T3CODE_THREAD_ID`, leaving standalone `codex` and `agy` sessions outside T3 Code untouched.
- **Recursion Guard**: `budget.py` detects `is_subagent` and `SKILL.md` forbids delegated child tasks from running the router or spawning nested subagents.
- **State Isolation**: Cached snapshots, switch locks, and audit logs (`switch-history.jsonl`) are written exclusively under `.state/` (git-ignored).

```text
t3-budget-router/
├── budget.py                          # Single-call quota reader, pressure router, post-turn switcher
├── models.json                        # Single source of truth for role bindings and policy thresholds
├── SKILL.md                           # Model-agnostic dynamic routing runbook
├── install.sh                         # Non-destructive installer / uninstaller (reads models.json)
├── templates/
│   ├── t3-global-rule.md              # T3CODE_THREAD_ID-scoped activation rule template
│   └── t3-settings.example.json       # Provider usageAccess reference snippet
├── README.md                          # English documentation
├── README.zh-CN.md                    # 中文文档
└── LICENSE                            # MIT + NO CLAUDE License (MITNC-1.0)
```

## License

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
