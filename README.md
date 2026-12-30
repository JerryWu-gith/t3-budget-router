# T3 Code Budget Router

[English](README.md) · [简体中文](README.zh-CN.md) · [MITNC-1.0](LICENSE)

Keep one main thread in [T3 Code](https://github.com/pingdotgg/t3code). Reuse its warm context for reasoning, architecture and edits. When a search or a test loop would fill that context with noise, give a temporary task a narrow brief and bring back only the evidence.

The router uses Python 3.9+ on macOS or Linux. It needs no third-party Python packages or always-on service. Kimi is optional and disabled by default.

## How it works

```mermaid
flowchart TD
    A["One active main thread"] --> B{"Would isolation save tokens or time?"}
    B -->|No| C["Work inline"]
    B -->|Yes| D["Check subscription quotas"]
    D --> E{"Usable subscription?"}
    E -->|Yes| F["Helium or Luna"]
    F --> G["One temporary task or independent parallel tasks"]
    E -->|No| H["Reconsider inline work"]
    H -->|Safe excerpts only| I["Optional Kimi API"]
    H -->|Local work possible| C
    G --> J["Return short evidence and drop temporary context"]
    I --> J
    J --> K["Main thread verifies and integrates"]
    C --> K
    subgraph Handoff["Separate post-turn check"]
        direction LR
        P["Astra Medium"] -->|Codex red and Gemini available| Q["Neon High"]
        Q -->|Codex recovers| P
    end
    K -.-> Handoff
```

**Inline** is the default. Compare the cost of briefing, rereading and checking a result with doing the work directly. **Ephemeral** isolates a noisy or self-contained task. **Parallel** runs independent tasks only when they save time. The main thread makes this choice. The script selects a target and returns a concurrency ceiling, never a required task count.

| Codex | Gemini | Temporary execution |
|---|---|---|
| Green | Green | Helium by default |
| Green | Yellow | Luna |
| Yellow | Green | Helium |
| Yellow | Yellow | Lower effective pressure, Helium on ties |
| Only one pool usable | — | That pool's lightweight model |
| Neither usable | — | Inline if possible, optional Kimi for approved excerpts |

Green and yellow are usable. Red, unknown and explicitly excluded providers are skipped. With both pools green, protect Gemini at or below 25% session or 20% weekly remaining by selecting Luna. The normal limit is two concurrent tasks. Three are allowed only with both pools green, no reserve and no forecast warning. The Kimi path allows one.

**Main handoff** is independent of temporary execution. The script schedules a short-lived worker when Codex is red and Gemini is usable. It normally returns to green Codex at 65% remaining or more. If Gemini is red, green or yellow Codex can take over sooner. Neon High is reserved for the main thread.

The worker locks the thread, waits for two idle observations, rechecks the run, model, quota and context, then verifies the configured model. It stops waiting after about three minutes. Long threads get handoff advice. Default limits are 36 messages for failover, 24 for return, 80,000 reported context tokens and 96,000 sampled message bytes. A new turn can still race the final CLI call. No background monitor runs between checks.

## Install

Configure Codex and Antigravity in T3 Code. Check that the model IDs in [models.json](models.json) are available on your account. The scripts use the local `t3` and `agy` CLIs.

```sh
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --with-t3-settings
python3 budget.py --no-auto-switch
```

For an existing checkout, run `git pull --ff-only` and rerun the installer. Start a new T3 thread to load updated instructions. The installer links the skill and updates managed blocks in Codex and Gemini instructions. Running without flags installs only the rules and links. `--with-t3-settings` merges model selections, favorites and usage access, backing up settings on first change. `--all` also changes a global Codex High default to Medium. `--uninstall` removes managed rules and skill links and retains T3 settings.

## Compact output

```json
{"execution_target":{"providerInstanceId":"antigravity","model":"gemini-helium-medium"},"max_parallel":2,"main_switch":"keep_current"}
```

Pass only an object target to T3's `delegate_task`. A string `"kimi"` selects the local helper. A null target disables delegation. If present, show `append_notice` once. Existing integrations reading `recommended_targets` must switch to this single target. See [SKILL.md](SKILL.md) for the dispatch contract.

```sh
python3 budget.py --verbose --no-auto-switch
python3 budget.py --exclude antigravity
python3 usage_report.py --since "$(date +%F)T00:00"
python3 -m unittest discover -s tests
```

Use `--exclude` once per failed provider in the same turn. Retry decisions never schedule a main switch. `--refresh` bypasses the Antigravity cache. Red means at most 5% remaining, at most 12% with over 25 minutes to reset, or at most 8% weekly. The router rejects expired readings and may use recent local Plus events in a single-account installation.

Forecasts use account-wide snapshots at least five minutes apart within 15/30-minute windows. The 300-minute planning horizon is not a runtime guarantee. The separate report matches T3 thread IDs to the local Codex and Antigravity caches and deduplicates request IDs. Unmatched rows can include other clients. Unkeyed records are skipped. Cache formats can change. Local state and switch history stay under `.state/`.

## Optional Kimi fallback

Set `KIMI_CN_API_KEY` in the execution environment. Create `.state/kimi.json` containing `{"enabled":true}`. To explicitly reuse a local Hermes China API key, use `{"enabled":true,"hermes_key":true}`. Remove the override to disable. Never commit keys.

```sh
python3 ~/.agents/skills/budget-router/kimi.py --match 'failure' tests/example.py
```

Run from the project root with explicit relative paths. Review all previewed paths and lines before adding `--send` to share approved excerpts with Moonshot CN. Filters cannot catch every secret. The helper cannot edit files or take over a thread. If the main model cannot start a turn, the helper can only be invoked manually.

Each request accepts up to 200 files, 24 kB of excerpts and 1,500 output tokens. The local ledger reserves estimated charges even for failed attempts. The default daily and monthly limits are CNY 2 and 30. Rates are planning assumptions. Check actual charges with the provider.
