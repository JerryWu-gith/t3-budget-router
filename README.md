# T3 Code Dynamic Budget Router

面向 **T3 Code**（`Codex` ChatGPT Plus + `Antigravity` Google AI Pro）的极轻量动态配额路由与上下文防火墙工具。纯 Python 3.9+ 标准库实现，零第三方依赖，无需常驻 MCP Schema。

## 核心目标

- **撑满 5 小时窗口并兼顾 7 天周限额**：不做“临期白嫖”，而是同时计算 5h 与周窗口的综合配速压力（`effective_pressure`），避免任一边周油箱提前见底。
- **零专家群聊表演 & 保住主线程 KV Cache**：日常主控锁定在甜点档 `GPT-6.3 Astra (Medium)`，首场实测 KV Cache 命中率达 `~97%`。
- **首轮秒读额度**：优先从单次 `t3 usage limits` 调用同时读取 Codex 与 Antigravity 快照（`~0.1s`），仅当 T3 快照超过 `15` 分钟未更新或传入 `--refresh` 时才回退调用 `agy usage --json`。

## 动态拓扑

| 拓扑态 | 触发场景 | 路由目标 | 省流策略 |
| :--- | :--- | :--- | :--- |
| **`T0` 主控直出** | 问答、`<30` 行已缓存文件微调 | 当前主控 | 不跑 `budget.py`、不建子线程，吃满 Prompt Cache |
| **`T1a` 脏活防火墙** | 全仓检索、读 `>4` 个陌生文件、长报错测试循环 | `Gemini Helium (Medium)` | 子线程消化噪音 Token，强制 `<40` 行净结论 + `file:line` 返回 |
| **`T1b` 单发深思算子** | 架构权衡、疑难根因定位 | 绿区 `GPT-6.3 Astra (High)`；黄/红区 `Gemini Carbon (High)` | 单轮纯推演后即销毁，剥离工具循环的 `High` 推理税 |
| **`T2` 隔离工人** | 独立可验收的子模块/并行分支 | 绿区 `GPT-6.3 Astra (Medium)`；黄/红区 `Gemini Neon (Medium)` | 黄区自动往综合压力更低的池子卸荷 |
| **`T3` 主控切换/回迁** | 红区故障转移 / Codex 重置后满血回迁 | 短会话回合后自动切；长会话附括号建议 | 回合结算静止后才执行 `t3 thread configure`，不断流 |

## 新机一键恢复

```bash
git clone <your-repo-url> ~/.agents/skills/budget-router
chmod +x ~/.agents/skills/budget-router/install.sh
~/.agents/skills/budget-router/install.sh
```

随后完成两处手动合并：
1. 将 [templates/t3-settings.example.json](templates/t3-settings.example.json) 中的字段合入 `~/.t3/userdata/settings.json`（开启 `antigravity.usageAccess: "allowed"` 及默认/兜底模型）。
2. 在 `~/.codex/config.toml` 中设置 `model_reasoning_effort = "medium"`。

## 目录结构

```text
budget-router/
├── SKILL.md                           # 渐进式加载的动态委派规则
├── budget.py                          # 单次秒读额度 + 周压力路由 + 后置自动切换器
├── models.json                        # 角色模型映射与水位阈值配置
├── install.sh                         # 一键软链与规则部署脚本
└── templates/
    ├── t3-global-rule.md              # 仅在 T3CODE_THREAD_ID 下激活的全局门控规则
    └── t3-settings.example.json       # T3 Code settings.json 参考片段
```
