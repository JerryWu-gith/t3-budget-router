# T3 Code Dynamic Budget Router

**English** · [简体中文](README.zh-CN.md)

Use **Codex** and **Gemini** together in [T3 Code](https://github.com/pingdotgg/t3code). The main thread starts on Codex Medium and handles small edits directly. For repository searches, long test runs, or complex design decisions, the router checks both subscriptions before recommending a model for each task. Gemini runs through Antigravity.

## How a request flows

```mermaid
flowchart TD
    M["T3 Code receives a request<br/>Codex · Medium ⇄ Gemini · Medium<br/>Short threads can switch after the turn"]
    M -->|"Questions or small edits to familiar files"| I["Work in the main thread<br/>Reuse cached context"]
    M -->|"Searches, tests, or complex design"| B["budget.py<br/>Check 5-hour and weekly quotas for both"]
    B --> D["T3 delegate_task<br/>Start only the tasks needed"]
    D --> S["Search or test<br/>Prefer lightweight Gemini<br/>Return fewer than 40 lines"]
    D --> H["Design or debug<br/>One High reasoning call"]
    D --> W["Build a separate module<br/>Choose by available quota"]
```

Suppose a test fails. If the main thread has already read the relevant files and the fix takes fewer than 30 lines, it can make the edit directly. If the fix requires searching the repository and rerunning tests, a child thread reads the logs and reports the file locations, cause, and test results. A difficult design decision can get a single High reasoning call.

The main thread can reuse its cached context (KV cache) and stay on Medium through routine file reads and commands. Each child thread finishes after its assignment. The main thread brings the results together.

## How the router chooses a model

[budget.py](budget.py) checks both the **5-hour rate limit and the 7-day quota**. Searches and tests go to a lightweight Gemini model unless Antigravity is red, in which case they go to Codex. For High reasoning and independent module development, the router uses the following rules.

| Codex status | Who handles reasoning and implementation? |
| --- | --- |
| Green | Codex |
| Yellow | Gemini if Antigravity is green, or if both are yellow and Antigravity is using quota at the same or a slower rate. Otherwise, Codex. |
| Red | Gemini unless Antigravity is also red. If both are red, Codex keeps the work. |

### When the main model switches

Delegating a task leaves the current turn on its original model. With automatic switching enabled, the router waits for the turn to finish and pending tasks to clear before changing the main model.

- **Codex → Gemini** requires Codex to be red, Antigravity to be outside the red zone, and the thread sample to contain at most 36 messages.
- **Gemini → Codex** requires Codex to be green with at least 65% of its 5-hour quota remaining and at most 24 messages in the thread sample.

For longer threads, the router only offers advice. Stay on the current model if you're wrapping up. Before starting a new module, summarize the work and open a fresh thread. If the problem depends on earlier discussion, you can switch back manually in the same thread.

<details>
<summary>Default thresholds and calculations</summary>

The router checks these rules in order. Adjust the thresholds under `policy` in [models.json](models.json).

1. **Red** applies if at most 5% of the 5-hour quota remains, at most 12% remains with more than 25 minutes until reset, or at most 8% of the weekly quota remains.
2. **Yellow** applies when 5-hour usage reaches 55% or the combined usage rate reaches 1.15.
3. Otherwise the status is **green**. Missing quota data produces `unknown`. When Codex is red, the router only excludes a red Antigravity status, so it may select Gemini even if Antigravity's status is `unknown`.

The usage rate is the fraction of quota spent divided by the fraction of time elapsed. For example, using 60% halfway through a 5-hour window gives a rate of 1.2. The calculation treats elapsed time as at least 10% of the window. Once weekly usage reaches 30%, the router takes the higher of the 5-hour rate and the weekly rate multiplied by 0.95.

</details>

## Installation

Use macOS or Linux with Python 3.9+ (standard library only). Configure Codex and Antigravity in T3 Code and make sure `t3` and `agy` (1.6+) are on your path.

```bash
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --all
```

The full installer creates skill symlinks, adds marked rules to `~/.codex/AGENTS.md` and `~/.gemini/GEMINI.md`, and links the rule into existing T3 Antigravity profiles. It also updates two settings files, saving a one-time `.pre-budget-router.bak` copy of each existing file before editing it.

- In `~/.t3/userdata/settings.json`, it updates the default model, fallback model, and favorites and allows quota access.
- In `~/.codex/config.toml`, it changes the top-level `model_reasoning_effort` from `"high"` to `"medium"` if set to `"high"`. This global setting also affects Codex sessions outside T3.

For a selective install or uninstall, run one of these commands from the repository directory.

```bash
./install.sh                       # Install skill links and rules only
./install.sh --with-t3-settings    # Also update T3 settings
./install.sh --with-codex-medium   # Also change Codex reasoning effort
./install.sh --uninstall           # Remove links and rules, keeping T3 and Codex settings
```

### Verify the installation

```bash
python3 ~/.agents/skills/budget-router/budget.py --no-auto-switch
```

Check `codex_zone` and `antigravity_zone` in the JSON output. Then inspect `recommended_targets` for the child models and `main_switch` for the main thread decision. This command won't schedule a switch. If Antigravity data looks stale, add `--refresh` to query `agy` directly.

## Changing models

Edit `provider`, `model`, `options`, and `label` for the relevant entries under `roles` in [models.json](models.json). If a model serves several roles, update each entry. Run `./install.sh --with-t3-settings` from the repository to sync the default model, fallback model, or favorites with T3.

| Task | Codex | Gemini |
| --- | --- | --- |
| Main thread and independent modules | `primary_main` | `fallback_main` |
| One High reasoning call | `deep_reasoning_primary` | `deep_reasoning_offload` |
| Searches and tests | `fast_scout_codex` | `fast_scout_offload` |

[SKILL.md](SKILL.md) explains how the main thread uses these recommendations. The [global rule](templates/t3-global-rule.md) runs only in a T3 Code main thread. Child threads do not delegate further. Quota snapshots, switch locks, and switch history stay in the local, Git-ignored `.state/` directory.

## One session in practice

In a 52-minute session spanning multiple repositories, the main thread reused 2,051,429 of 2,116,311 input tokens from cache (96.9%). Two search tasks made at least 26 searches and file reads between them and returned 20 and 26 lines respectively. Checking both quotas through T3 took about 0.28 seconds in that session. Timing varies with cache freshness and network conditions.

## License

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
