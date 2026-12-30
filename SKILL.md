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

## 2. Dynamic Execution Topologies (`T0` / `T1a` / `T1b` / `T2`)

Read `codex_zone`, `antigravity_zone`, `recommended_targets`, and `main_switch` from `budget.py` JSON output and select the lightest topology that satisfies the task. All concrete provider/model selections come exclusively from `recommended_targets.<slot>.delegate_target`.

### `T0` — Main Thread Inline
- Keep coupled edits and final synthesis directly in the active Main Thread.
- Avoid delegating small edits on files already present in the warm prompt cache to prevent cold-start re-read overhead.

### `T1a` — Ephemeral Context Isolation (`scout_or_dirty_loop`)
- **Trigger**: Repository-wide searches, reading multiple unfamiliar files, or executing test/build/lint loops with verbose output.
- **Action**: Dispatch a child task via `delegate_task` with `target` set to `recommended_targets.scout_or_dirty_loop.delegate_target` in the shared workspace (omit `isolation` or pass `"shared"`).
- **Mandatory Output Contract**: End every `T1a` prompt with:
  > `Return ONLY a concise report (<40 lines): exact file:line pointers, key findings, and concrete outcome. Do NOT paste full file contents or raw terminal logs.`

### `T1b` — Surgical Deep-Reasoning Leaf (`deep_architecture`)
- **Trigger**: High-stakes architecture optimization, concurrency/state-machine design, or subtle multi-layer defect analysis requiring elevated reasoning effort.
- **Action**: Keep Main at its default reasoning effort to avoid paying elevated reasoning cost across sequential file-reading steps. Distill constraints and relevant pointers into a self-contained brief, dispatch **one bounded `delegate_task`** to `recommended_targets.deep_architecture.delegate_target`, then apply or synthesize the returned design in Main.
- *(When running on the fallback provider while `codex_zone == "green"`, routing a `T1b` or `T2` task to the primary provider also initiates its refreshed 5-hour rolling window.)*

### `T2` — Isolated Implementation Worker (`isolated_implementation`)
- **Trigger**: Self-contained submodules, scripts, or parallel slices that can be implemented and verified independently (particularly when the primary pool is in `yellow` or `red`).
- **Action**: Call `delegate_task` with `target` set to `recommended_targets.isolated_implementation.delegate_target`. Set `"isolation": "worktree"` only when parallel uncommitted changes in the primary workspace would conflict.

---

## 3. T3 Code `delegate_task` Protocol

- Call `orchestrator_capabilities` once per thread before your first `delegate_task`.
- Pass `recommended_targets.<slot>.delegate_target` verbatim as `target` (preserving canonical `options` array format when present):
  ```json
  {
    "task": "<self-contained brief + output contract>",
    "target": {
      "providerInstanceId": "<from delegate_target>",
      "model": "<from delegate_target>",
      "options": [{"id": "<key>", "value": "<value>"}]
    }
  }
  ```
  *(Omit `"options"` when `delegate_target` does not include it.)*
- If running inside an ACP session where T3 MCP tools are absent and `T3_ACP_MCP_NODE` is set, use T3's `acp-mcp-call delegate_task` fallback.
- Wait for completion notifications; do not poll `task_status` in a loop.

---

## 4. Post-Turn Main Reconfiguration & Long-Session Advice (`T3`)

**Never** call `t3 thread configure` synchronously during an active turn (mutating a live turn terminates its event stream). `budget.py` schedules an asynchronous detached post-turn switcher when safe:

1. **`main_switch.action == "auto_failover_scheduled"` or `"auto_failback_scheduled"`**:
   - Append `main_switch.append_notice` verbatim as a single line at the end of your reply.

2. **`main_switch.action == "advise_failover_long_session"`**:
   - Append `main_switch.append_notice` at the end of your reply and offer to produce a concise 10-line state summary for a fresh thread.

3. **`main_switch.action == "advise_failback_long_session"`**:
   - Do not force a switch. Let `<primary_label>` be `main_switch.target.label`. Evaluate the remaining work phase and append **one decisive bracketed recommendation** at the end of your reply:
     - **Case A (Final verification / minor edits)**:
       `（配额与模型建议：<primary_label> 的 5h 配额已恢复，但当前任务处于收尾阶段且上下文已热，建议保留当前模型完成收尾，后续新任务再切换至 <primary_label>）`
     - **Case B (New module / major design phase)**:
       `（配额与模型建议：<primary_label> 的 5h 配额已恢复，接下来将进入新模块或重大设计阶段且当前会话历史较长，建议先生成 10 行状态摘要，再新建干净的 <primary_label> 会话继续）`
     - **Case C (Complex issue tightly coupled to current long history)**:
       `（配额与模型建议：<primary_label> 的 5h 配额已恢复；当前难题强依赖现有长上下文且需要更高推理质量，建议在顶部模型选择器直接切回 <primary_label> 原地接管，一次性文本预热开销极低）`
