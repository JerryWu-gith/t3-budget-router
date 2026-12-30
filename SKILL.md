---
name: budget-router
description: >-
  Dynamic quota-aware routing and context-firewall delegation across Codex
  (GPT-6.3 Astra) and Antigravity (Gemini Neon, Carbon, Helium) in T3 Code.
  Activate at the start of any non-trivial architecture design, multi-file
  coding task, unfamiliar codebase exploration, debugging loop, or test-fix
  cycle to preserve 5-hour quota, protect main-thread KV cache, and auto-switch
  main models across quota red-zones and resets.
---

# Dynamic Budget Router & Context Firewall (T3 Code)

Use this skill to sustain 4-5 hours of active work per 5-hour subscription window across **Codex (`gpt-6.3-astra`)** and **Antigravity (`gemini-4-neon`, `gemini-4-carbon`, `gemini-helium`)** without specialist roleplay theater or main-thread context pollution.

## 1. When to Run `budget.py` (Zero-Overhead Gate)

- **Top-level Main Thread ONLY**: If you are running as a delegated subagent / child task, STOP — do NOT run `budget.py` and do NOT spawn nested subagents; complete your assigned brief directly.
- **Skip (`T0` Inline)** for trivial turns: conversational Q&A, single-file tweaks (`<30` lines) where the file is already in context, or quick follow-ups. Just answer or edit directly in the Main Thread to maximize KV Cache hits.
- **Run once at turn start** before any of:
  1. Hard architecture design, system trade-offs, or tricky root-cause debugging;
  2. Repo-wide search, reading `>4` unfamiliar files, or tracing unfamiliar call chains;
  3. Running test/build/lint-fix loops with verbose terminal output;
  4. Implementing an isolated module/feature, or whenever you haven't checked quota in `>20` minutes during active work.

Run:

```bash
python3 ~/.agents/skills/budget-router/budget.py
```

---

## 2. Dynamic 4-State Topology Rules

Read `codex_zone`, `recommended_targets`, and `main_switch` from `budget.py` JSON output and pick the lightest topology that fits:

### `T0` — Main Thread Inline (Default for warm-context work)
- Keep coupled edits and top-level synthesis directly in the Main Thread (`GPT-6.3 Astra Medium` or current Main).
- Never delegate tiny edits whose files are already loaded in your prompt cache (avoids cold-start re-read tax).

### `T1a` — Context-Firewall Scout / Dirty-Loop Leaf (`scout_or_dirty_loop`)
- **Trigger**: Searching across a repo, reading many unfamiliar files to map how something works, or running test/build/lint-fix loops that dump long logs.
- **Action**: Call T3's `delegate_task` with `target` set to `recommended_targets.scout_or_dirty_loop.delegate_target` (typically `antigravity` / `gemini-helium-medium`) and shared workspace (omit `isolation` or `"shared"`).
- **Mandatory Brief Constraint**: End every `T1a` task prompt with:
  > `Return ONLY a concise report (<40 lines): exact file:line pointers, key findings, and concrete outcome. Do NOT paste full file contents or raw terminal logs.`

### `T1b` — Surgical Deep-Architecture Leaf (`deep_architecture`)
- **Trigger**: High-stakes architecture optimization, complex state/concurrency trade-offs, subtle multi-layer bugs, or design validation where `High` reasoning depth materially improves quality.
- **Why**: Never burn `High` reasoning tokens across 15+ mechanical file-reading tool steps. Keep Main at `Medium` and fire **one bounded `delegate_task`** to `recommended_targets.deep_architecture.delegate_target` (`GPT-6.3 Astra High` in Green zone, or `Gemini Carbon High` when offloading to Google AI Pro).
- **Action**: Distill the exact problem, constraints, and relevant code snippets/paths into a self-contained brief, delegate once, then apply or synthesize the returned blueprint in Main.
- *(Note: If you are currently running on `antigravity` as fallback Main and `budget.py` shows `codex_zone == "green"`, delegating a `T1b` or `T2` task to `codex` also immediately wakes up Codex's fresh 5-hour rolling timer so it doesn't sit idle.)*

### `T2` — Isolated Module Worker (`isolated_implementation`)
- **Trigger**: A self-contained submodule, script, or parallel slice that can be implemented and verified independently (especially when `codex_zone == "yellow"` or `"red"`).
- **Action**: Call `delegate_task` with `target` set to `recommended_targets.isolated_implementation.delegate_target`. Add `"isolation": "worktree"` only if parallel uncommitted edits in the main workspace would conflict.

### Calling `delegate_task` in T3 Code
- Per T3 Code orchestration rules, call `orchestrator_capabilities` once per thread before your first `delegate_task`.
- Use the `delegate_task` MCP tool directly when declared (or via T3's `tool_search` + `tool_call` if deferred):
  ```json
  {
    "task": "<self-contained brief + <40-line output contract>",
    "target": {
      "providerInstanceId": "antigravity",
      "model": "gemini-helium-medium"
    }
  }
  ```
  *(Include `"options": [{"id": "reasoningEffort", "value": "high"}]` inside `target` when `delegate_target` includes `options`.)*
- If running inside an ACP session where T3 MCP tools are absent but `T3_ACP_MCP_NODE` is set in env, follow T3's built-in `acp-mcp-call delegate_task` fallback.
- Wait for completion wakeup; never poll `task_status` in a busy loop.

---

## 3. Main Model Auto-Switch & Long-Session Bracketed Advice (`T3`)

**Never** call `t3 thread configure` synchronously mid-turn yourself (mutating an active turn tears down the live event stream). `budget.py` handles post-turn detached switching safely after your turn settles:

1. **`main_switch.action == "auto_failover_scheduled"` or `"auto_failback_scheduled"`**:
   - `budget.py` has already spawned a background post-turn switcher that waits for your turn to settle to `idle` and then switches the thread automatically.
   - Simply append `main_switch.append_notice` verbatim as a single line at the very end of your response.

2. **`main_switch.action == "advise_failover_long_session"`**:
   - Append `main_switch.append_notice` at the end of your response, and offer to output a 10-line handoff summary if the user wants to open a fresh thread.

3. **`main_switch.action == "advise_failback_long_session"`** (Current Main is Antigravity, Codex 5h is back to Green `>=65%`, and current session has `>24` messages):
   - Do **not** force a switch. Evaluate what remains in the user's task and append **one decisive bracketed suggestion** at the end of your reply choosing the best fit among these three cases:
     - **Case A (Task is wrapping up / minor polish left)**:
       `（额度与模型建议：Codex 6.3 Astra 5h 额度已恢复满血，但当前任务已处于收尾/局部微调阶段且当前上下文已热，建议直接留在当前模型收完尾，下个新任务再开 6.3 Astra Medium）`
     - **Case B (About to start a new module / heavy design phase)**:
       `（额度与模型建议：Codex 6.3 Astra 已恢复满血，且接下来要进入新模块/重逻辑设计，当前会话历史较厚，建议让我吐一段 10 行交接摘要，直接新开一个干净的 6.3 Astra Medium 会话接力）`
     - **Case C (Hard problem tightly coupled to current long conversation history)**:
       `（额度与模型建议：Codex 6.3 Astra 已恢复满血；当前难点既强依赖本轮长上下文又吃深层推理，建议现在直接在顶部模型栏切回 GPT-6.3 Astra Medium 原地接管，一次性文本预热不到 1% 额度）`
