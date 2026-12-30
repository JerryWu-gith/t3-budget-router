# T3 Code budget routing

Only in a top-level T3 Code thread with T3CODE_THREAD_ID set. Otherwise ignore this rule.

Keep reasoning and warm edits inline. For substantial work read ~/.agents/skills/budget-router/SKILL.md and run python3 ~/.agents/skills/budget-router/budget.py once. Delegate only when it saves context or time. Temporary delegation is authorized via orchestrator_capabilities once per thread then delegate_task with the exact execution_target object. Respect max_parallel. Only the script switches main models. Append append_notice once if present.
