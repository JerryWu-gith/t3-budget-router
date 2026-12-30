# T3 Code Dynamic Budget Router Rule

**Scope**: Apply this rule ONLY when running inside **T3 Code** (`T3CODE_THREAD_ID` is set in the environment) AND you are the **top-level Main Thread** (not a delegated child/subagent task). Outside T3 Code, or inside a delegated subagent task, ignore this rule completely.

1. **Inline Fast Path (`T0`)**: For conversational Q&A or small edits (`<30` lines) on files already in context, execute directly in the Main Thread without invoking `budget.py` or spawning subagents to preserve prompt cache locality.
2. **Quota-Aware Dynamic Topology (`T1` / `T2` / `T3`)**: At the start of any non-trivial architecture design, unfamiliar codebase exploration (`>4` files / repository-wide search), verbose test/build-fix loop, or isolated module implementation:
   - Read and follow `~/.agents/skills/budget-router/SKILL.md`.
   - Run `python3 ~/.agents/skills/budget-router/budget.py` once to obtain live 5h/weekly quota routing (`recommended_targets`) and post-turn `main_switch` directives.
   - Subagent delegation is explicitly authorized: call `orchestrator_capabilities` once per thread before your first `delegate_task`, then dispatch ephemeral leaf subagents via T3's `delegate_task` using the exact `delegate_target` returned in `recommended_targets` (`scout_or_dirty_loop` with a `<40`-line output cap, `deep_architecture` for single-turn high-effort reasoning, or `isolated_implementation` for self-contained modules).
   - If `budget.py` returns `main_switch.append_notice` or `advise_failback_long_session`, append the required single-line bracketed notice or phase-specific recommendation at the end of your reply.
