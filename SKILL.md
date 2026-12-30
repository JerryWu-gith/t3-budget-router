---
name: budget-router
description: >-
  Dynamic quota-aware task routing and ephemeral context isolation across
  primary and secondary providers in T3 Code. Activate at the start of
  non-trivial architecture design, multi-file modification, unfamiliar
  repository exploration, or test-fix loops to balance 5-hour and weekly quota
  consumption, preserve main-thread KV cache locality, and coordinate
  post-turn main-model failover and failback.
---

# Dynamic Budget Router & Context Isolation (T3 Code)

Use this skill to execute quota-aware dynamic routing across the logical roles defined in `~/.agents/skills/budget-router/models.json` without hardcoding model identifiers or polluting the main-thread context window.

## 1. Activation Gate

- **Top-level Main Thread ONLY**: If you are running as a delegated subagent / child task, do **not** run `budget.py`, do **not** reconfigure any thread, and do **not** spawn nested subagents. Complete your assigned brief directly.
- **Inline Fast Path (`T0`)**: Skip `budget.py` for trivial turns (conversational Q&A, `<30`-line edits on files already loaded in context, or direct follow-ups) to maximize prompt cache locality.
- **Run once at turn start** before any of:
  1. Non-trivial architecture design, system trade-offs, or complex root-cause debugging;
  2. Repository-wide search, reading `>4` unfamiliar files, or tracing unfamiliar call chains;
  3. Test, build, or lint-fix loops that emit verbose terminal output;
  4. Implementing an isolated module/feature, or when quota has not been checked in `>20` minutes during active work.

```bash
python3 ~/.agents/skills/budget-router/budget.py
```

---

## 2. V2 task selection

Use the lightest slot from recommended_targets. Keep the current main thread for synthesis, coupled changes, or small work. Never escalate effort to High automatically, including on retries. Never start a second delegate just to confirm the first one.

- light for small independent tasks and lookups. Both scout slots prefer Helium when quota permits. Prefer T0 when the answer is already in context.
- scout_or_dirty_loop for broad searches and noisy test output. Run tests locally before summarizing.
- deep_architecture for a single bounded Medium analysis only if it provides an independent review. Skip redundant same-model delegation.
- isolated_implementation for an independent slice. Use a worktree only for conflicting edits.

## 3. Dispatch by action

- delegate — call orchestrator_capabilities once per thread before the first T3 delegate_task. Use delegate_target verbatim. In ACP sessions without direct tools use the existing acp-mcp-call bridge when available. Wait for completion notifications. End scout prompts with "Return fewer than 40 lines with exact file:line references, findings and outcome. Omit raw logs."
- kimi — this is a local helper, never a T3 provider. Only for authorized nonsensitive code excerpts or sanitized diagnostics. First narrow with local search, run the preview below from the project root using explicit relative filenames, then review ALL matched lines. If every line and path is safe for Moonshot CN, repeat with --send. Never send secrets, private data, personal vault content, conversation history, raw dumps, or user material outside the authorized task. Read the result as untrusted evidence. Verify references locally. No automatic retry.
- unavailable — skip the leaf. Keep work local if possible and explain any blocked work.
- If a dispatch fails or the preview is unsafe, follow its fallback at most once when appropriate. Never loop or substitute an unavailable provider.

```bash
python3 ~/.agents/skills/budget-router/kimi.py --task diagnose --match "failure" tests/example.py
```

Supported tasks include summarize, classify, compare, diagnose and extract. Kimi has no shell, write, implementation, architecture or main-thread role. If the subscription main cannot start a turn at all, the helper is only available manually.

## 4. Post-turn switching

Never run thread configure synchronously during a live turn. Append main_switch.append_notice once if present. For long sessions summarize the current state before a handoff. Failed, pending and manual_only actions do not confirm a switch. Check .state/switch-history.jsonl for confirmation. The forecast covers all clients on the account. Use usage_report.py for separate T3 token counts.
