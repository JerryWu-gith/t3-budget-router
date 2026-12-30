# T3 Code Dynamic Budget Router Rule

**Scope**: Apply this rule ONLY when running inside **T3 Code** (`T3CODE_THREAD_ID` is set in the environment) AND you are the **top-level Main Thread** (not a delegated child/subagent task). Outside T3 Code, or inside a delegated subagent task, ignore this rule completely.

1. **Inline Fast Path (`T0`)**: For conversational Q&A or small edits (`<30` lines) on files already in context, execute directly in the Main Thread without invoking `budget.py` or spawning subagents to preserve prompt cache locality.
2. **Quota-Aware Dynamic Topology (`T1` / `T2` / `T3`)**: At the start of any non-trivial architecture design, unfamiliar codebase exploration (`>4` files / repository-wide search), verbose test/build-fix loop, or isolated module implementation:
   - Read and follow `~/.agents/skills/budget-router/SKILL.md`.
   - Run `python3 ~/.agents/skills/budget-router/budget.py` once to obtain live 5h/weekly quota routing (`recommended_targets`) and post-turn `main_switch` directives.
   - V2 never raises effort to High. Use Medium for main, architecture and implementation. Read each slot's action before execution. For delegate, delegation is explicitly authorized via T3 delegate_task with the exact delegate_target after orchestrator_capabilities once per thread. For kimi, use only the read-only helper and the privacy checks in SKILL.md. For unavailable, skip dispatch. Never invent a provider target.
   - Append main_switch.append_notice once if present. A scheduled switch still requires an idle thread and quota recheck.
