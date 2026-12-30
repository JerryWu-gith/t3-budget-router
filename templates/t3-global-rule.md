# T3 Code Dynamic Budget Router Rule

**Scope**: Apply this rule ONLY when running inside **T3 Code** (`T3CODE_THREAD_ID` is set in the environment) AND you are the **top-level Main Thread** (not a delegated child/subagent task). Outside T3 Code, or inside a delegated subagent task, ignore this rule completely.

1. **Fast Path (`T0`)**: For conversational Q&A or small edits (`<30` lines) on files already in context, handle directly in the Main Thread without running `budget.py` or spawning subagents (preserve KV Cache).
2. **Quota-Aware Dynamic Topology (`T1` / `T2` / `T3`)**: At the start of any non-trivial architecture design, unfamiliar codebase exploration (`>4` files / repo-wide search), verbose test/build-fix loop, or isolated module implementation:
   - Read and follow `~/.agents/skills/budget-router/SKILL.md`.
   - Run `python3 ~/.agents/skills/budget-router/budget.py` once to get live 5h/weekly quota routing (`recommended_targets`) and post-turn `main_switch` status.
   - Delegation is explicitly authorized: call `orchestrator_capabilities` once per thread before your first `delegate_task`, then dispatch disposable leaf subagents via T3's `delegate_task` (`Gemini Helium Medium` for noisy scouting/test loops with `<40`-line output cap; `GPT-6.3 Astra High` or `Gemini Carbon High` for single-turn deep architectural reasoning; `Gemini Neon Medium` or `GPT-6.3 Astra Medium` for isolated module work).
   - If `budget.py` returns a `main_switch.append_notice` or `advise_failback_long_session`, append the required single-line bracketed notice/recommendation at the end of your reply.
