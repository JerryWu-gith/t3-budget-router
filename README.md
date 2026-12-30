# T3 Code Dynamic Budget Router V2

**[English](README.md) | [简体中文](README.zh-CN.md)**

`MIT + NO CLAUDE (MITNC-1.0)` · `Python 3.9+ Stdlib Only` · `T3 Code`

A lightweight, model-agnostic quota router and ephemeral context isolation layer for dual-subscription workflows (e.g., **ChatGPT Plus / Codex** + **Google AI Pro / Antigravity**) orchestrated through [T3 Code](https://github.com/pingdotgg/t3code).

## V2 policy

Astra Medium leads. Neon Medium takes over after a short turn when Codex is red and Gemini is verified green or yellow. Architecture reviews use Astra Medium or Carbon Medium, with Neon Medium available when conserving Gemini. The router never raises effort automatically. Manual model selections outside router control are independent.

| Work | First choice | Alternatives |
|---|---|---|
| Small independent task or lookup | Helium | Luna during Gemini reserve, optional Kimi for excerpts |
| Large search and noisy test evidence | Helium | Kimi under Gemini pressure, Luna if available |
| Implementation | Astra Medium | Neon Medium |
| Both subscriptions exhausted | Skip unavailable work | Kimi for excerpt analysis only |

The quota reader matches exact window IDs, rejects expired snapshots and falls back to recent local Plus rate events for a single-account installation or the Antigravity CLI. A missing reading is unknown. Red means at most 5% remaining, at most 12% with over 25 minutes left, or at most 8% weekly. Reserve Gemini for main work at 25% session or 20% weekly. Carbon needs at least 45% session headroom. Settings live in [models.json](models.json).

Switches take a per-thread lock, require two idle observations and recheck the run, model, quota and context before configuration. A new run or changed selection cancels the attempt. Limits are 36 messages for failover, 24 for return, 80k reported context tokens and 96k sampled message bytes. The worker waits up to about three minutes. See .state/switch-history.jsonl. A new turn can still race the final CLI call. Return normally requires green Codex with at least 65% remaining. A red Gemini pool allows earlier return to green or yellow Codex.

## Optional Kimi fallback

Set KIMI_CN_API_KEY in the execution environment and create .state/kimi.json containing `{"enabled":true}`. For an existing local Hermes China API key, opt in with `{"enabled":true,"hermes_key":true}`. Never commit credentials. Remove the local override to disable. See [SKILL.md](SKILL.md) for the preview and explicit --send step. Only approved matched lines go to Moonshot CN. Review every preview because pattern checks cannot guarantee redaction.

Limit each request to 200 explicit files, 24 kB of excerpts and 1,500 output tokens. Two concurrent requests maximum. The local ledger reserves estimated CNY from request bytes plus output capacity, including failed attempts. Defaults are 2 per local day and 30 per month. The rates are planning assumptions, not provider billing guarantees. Use the provider billing dashboard for actual charges. This helper cannot restart an exhausted main session.

## Measuring usage

Run these in the installation directory. The forecast uses account snapshots over 15 and 30 minutes, requiring samples at least five minutes apart in one window. The 300-minute target is a planning horizon. No runtime is guaranteed. The report uses T3's local v23 Codex and v1 Antigravity caches with native thread IDs, omits unkeyed records and deduplicates requests. Unmatched rows can include unrelated clients. Refresh T3 usage first. Internal cache formats may change.

```bash
python3 budget.py --no-auto-switch
python3 usage_report.py --since "$(date +%F)T00:00"
python3 -m unittest discover -s tests
```

## Deployment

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

## License

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
