# T3 Code Dynamic Budget Router

**[English](README.md) | [简体中文](README.zh-CN.md)**

`MIT + NO CLAUDE (MITNC-1.0)` · `Python 3.9+ 零依赖` · `T3 Code (Codex + Antigravity)`

一个面向 **ChatGPT Plus (Codex) + Google AI Pro (Antigravity)** 双订阅用户的极轻量动态配额路由与上下文防火墙工具，基于 [T3 Code](https://github.com/pingdotgg/t3code) 原生能力构建。

**没有固定专家群聊表演，没有常驻 MCP 工具 Schema 膨胀**——只有三个核心文件（`budget.py` + `SKILL.md` + `models.json`），帮你在 ~\$40/月 的双持订阅下，稳定撑满 5 小时窗口中的 **4–5 小时有效开发**，同时保住主线程接近 97% 的 KV Cache 命中率。

---

## 为什么做这个项目？

很多个人开发者和学生党都选择了 **\$20 ChatGPT Plus + \$20 Google AI Pro** 的高性价比组合（成本只有 \$200 档的五分之一），但单开一个 Codex 5 小时窗口往往 **1 小时左右就见底**。真正的病根通常不是写的代码太多，而是**三个隐形额度杀手**：

1. **整会话 `High` 推理税**：把主会话默认开在 `GPT-6.3 Astra (High)` 时，一场会话里 150–200 步机械工具调用（搜代码、列目录、读模板文件、跑测试看日志）都在按 `High` 档狂烧隐藏推理 Token，而真正需要 `High` 智力的往往只有中间 1–2 步架构决策。
2. **会话中途跨家硬切（KV Cache 清零 + 事件流中断）**：OpenAI 与 Google 的服务端 KV Cache 物理不互通；回合流式输出中途切 Provider 会直接断流报错，频繁左右横跳还会触发昂贵的冷重灌（Cold Prefill）。
3. **固定多专家“群聊表演”**：让固定的 `PM`、`架构师`、`Reviewer` 反复对话讨论，既严重污染主上下文，又同时消耗两边订阅的额度。

### 实机验证数据

| 关键指标 | 真实工程会话实测结果 |
| :--- | :--- |
| **主线程 KV Cache 命中率** | **`96.9%`**（52 分钟多仓库工程会话，`2,051,429 / 2,116,311` 输入 Token 命中缓存） |
| **双端额度读取耗时** | **`~0.28s`** 冷启动（单次调用 `t3 usage limits`，仅超过 15 分钟未刷新时回退 `agy usage --json`） |
| **脏活上下文隔离** | 两个 `Gemini Helium (Medium)` 子线程消化 **26+ 次检索与文件读取**，仅回传 **20 / 26 行**精确 `file:line` 结论 |
| **常驻 Schema 开销** | **`0` MCP Token**（普通 Python 标准库脚本，仅在重任务前按需调用一次） |

---

## 架构设计

核心原则是：**主控稳定留在甜点档 `GPT-6.3 Astra (Medium)` 保缓存，脏活与单发深思通过 T3 原生 `delegate_task` 弹性卸载，真正需要换主控时由后台脱离进程等待回合彻底静止后再切换。**

```mermaid
flowchart TD
    U["用户指令"] --> T3["T3 Code ($T3CODE_THREAD_ID)"]
    T3 --> M1["主力主控: GPT-6.3 Astra (Medium)"]
    T3 -.->|"回合后置脱离切换器 (红区 / 满血回迁)"| M2["替补主控: Gemini Neon (Medium)"]
    M1 <-->|"仅在回合 idle/completed 后执行"| M2

    M1 -->|"小改动 (<30 行) / 已缓存上下文"| T0["T0: 主线程直出 (零冷启动税)"]
    M1 -->|"重任务 / 陌生仓库 / 长日志测试循环"| B["budget.py (~0.28s 标准库)"]
    M2 -->|"重任务 / 陌生仓库 / 长日志测试循环"| B

    B --> L1["t3 usage limits (一次同时读 Codex + Antigravity)"]
    B --> L2["回退: agy usage --json (快照超 15 分钟时)"]
    B --> L3["t3 thread show (当前 Provider / 消息厚度 / is_subagent)"]

    B --> T1a["T1a: 脏活防火墙 (Gemini Helium Medium)<br/>全仓搜索 / 测试报错循环 -> 强制 <40 行返回"]
    B --> T1b["T1b: 单发深思算子<br/>绿区: 6.3 Astra (High) | 黄红区: Carbon (High)"]
    B --> T2["T2: 隔离模块工人<br/>绿区: 6.3 Astra (Medium) | 黄红区: Neon (Medium)"]
```

### 四态动态拓扑

| 拓扑态 | 触发条件 | 路由目标 | 省流逻辑 |
| :--- | :--- | :--- | :--- |
| **`T0` 主控直出** | 闲聊问答、`<30` 行已缓存文件修改 | 当前主控（`6.3 Astra Medium`） | 不调 `budget.py`、不派子线程，吃满 Prompt Cache |
| **`T1a` 脏活防火墙** | 全仓检索、读 `>4` 个陌生文件、长日志测试/编译循环 | `Gemini Helium (Medium)` | 子线程扛下 30k+ 噪音 Token，强制只回 `<40` 行结论 + `file:line`，用完即焚 |
| **`T1b` 单发深思算子** | 复杂架构权衡、并发/状态机设计、疑难根因定位 | 绿区：`GPT-6.3 Astra (High)`<br/>黄/红区：`Gemini Carbon (High)` | 把 `High` 推理从 150+ 步工具循环里剥离成单次纯推演，拿完蓝图即销毁 |
| **`T2` 隔离工人** | 边界清晰、可独立验收的子模块（可选 `isolation: "worktree"`） | 绿区：`GPT-6.3 Astra (Medium)`<br/>黄/红区：`Gemini Neon (Medium)` | Codex 升温时无感把实现算力转移至 Google AI Pro 池 |
| **`T3` 主控切换/回迁** | Codex 进红区，或重置后恢复绿区（`>=65%`） | 短会话：回合后自动静默切<br/>长会话：三选一括号建议 | 零中途断流；避免重置后一直被锁在替补模型上 |

### 5 小时限流阀与 7 天周限额联合调度

**5 小时窗口只是 7 天周总油箱上的瞬时限流阀**——每一个消耗的 Token 都会同步计入周限额。因此本工具同时计算 5h 与周窗口的综合配速压力：

```text
pressure_5h     = 已用 5h 比例 / max(0.10, 已过 5h 时间比例)
pressure_weekly = 已用周比例   / max(0.10, 已过周时间比例)
effective_p     = max(pressure_5h, 0.95 * pressure_weekly)   # 周已用 >= 30% 时生效
```

- **🟢 绿区**：`6.3 Astra (Medium)` 主控 + 单发 `6.3 Astra (High)` 深思 + `Gemini Helium (Medium)` 探路。
- **🟡 黄区**：主控**继续留在 `6.3 Astra (Medium)` 保 KV Cache**；仅当 Antigravity 为绿区或其综合压力 `<=` Codex 时，才把 `T1b`/`T2` 卸荷到 Antigravity，防止把另一边更紧的周油箱提前烧穿。
- **🔴 红区**：Codex 余量 `<=12%` 且距重置 `>25` 分钟（或 `<=5%`）时，派生后台脱离进程等待当前回合彻底变为 `idle`/`completed`，自动把 `<=36` 条消息的会话切至 `Gemini Neon (Medium)`。
- **🔄 满血回迁闭环**：自动修正 `now >= resetsAt` 的过期缓存（识别为 `100%` 满血待激活）。若在替补主控里发现 Codex 已重置回绿区（`>=65%`）：
  - **短会话（`<=24` 条消息）**：回合结束后后台**自动静默切回 `6.3 Astra (Medium)`**；
  - **长会话（`>24` 条消息）**：不盲目冷重灌，由主控按当前任务阶段在回复末尾给出一句**括号建议**（① 收尾微调留原模型收完 / ② 新模块阶段吐 10 行摘要重开干净 `6.3 Medium` / ③ 强依赖长历史难题直接在顶部模型栏原地切回 `6.3 Medium`）。

---

## 快速部署

### 环境要求

- macOS / Linux，**Python 3.9+**（纯标准库，无需安装任何第三方包）
- [T3 Code](https://github.com/pingdotgg/t3code)（`t3` 命令在 `PATH` 中）
- 在 T3 Code 中已登录 **Codex**（ChatGPT Plus）与 **Antigravity**（`agy` CLI v1.6+，Google AI Pro）

### 一键完整安装（推荐）

```bash
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
~/.agents/skills/budget-router/install.sh --all
```

`install.sh --all` 会安全、幂等地完成以下配置：
1. 将技能软链至 `~/.codex/skills/budget-router` 与 `~/.gemini/config/skills/budget-router`。
2. 以 `<!-- BEGIN T3-BUDGET-ROUTER --> ... <!-- END T3-BUDGET-ROUTER -->` 标记块**无损增量写入** `~/.codex/AGENTS.md` 与 `~/.gemini/GEMINI.md`（不覆盖你原有的任何规则），写入 `~/.gemini/config/rules/t3-budget-router.md`，并软链进现有 T3 Antigravity 配置目录。
3. 无损合入 `~/.t3/userdata/settings.json`（设置默认 `gpt-6.3-astra medium`、兜底 `gemini-4-neon-medium`、收藏夹置顶与 `usageAccess: "allowed"`，首次修改自动生成 `.pre-budget-router.bak` 备份）。
4. 将 `~/.codex/config.toml` 顶层的 `model_reasoning_effort` 从 `"high"` 改为 `"medium"`（首次修改自动生成 `.pre-budget-router.bak` 备份）。

### 按需安装与无损卸载

```bash
# 仅安装技能软链与全局规则（不动 T3 和 Codex 配置文件）
~/.agents/skills/budget-router/install.sh

# 单独开启某项配置合并
~/.agents/skills/budget-router/install.sh --with-t3-settings
~/.agents/skills/budget-router/install.sh --with-codex-medium

# 一键干净卸载（完整保留你原有的其他 AGENTS.md / GEMINI.md 规则与 T3 配置）
~/.agents/skills/budget-router/install.sh --uninstall
```

### 验证安装

```bash
python3 ~/.agents/skills/budget-router/budget.py
```

正常情况下会在 `~0.2–0.3s` 内返回包含 `codex_zone`、`antigravity_zone`、`recommended_targets`、`main_switch` 的 JSON。传入 `--refresh` 可强制绕过缓存直接调用 `agy usage --json`。

---

## 自定义与安全护栏

- **模型与阈值调参**：直接修改 [`models.json`](models.json)（例如更换替补主控、调整 `yellow_used_pct`、`weekly_yellow_used_pct` 或长短会话切换线），立即生效无需重启。
- **严格限定 T3 Code 作用域**：全局规则通过 `T3CODE_THREAD_ID` 门控——你在终端或桌面端单独使用 `codex` / `agy` 时完全不受影响。
- **防递归派单护栏**：`budget.py` 内置 `is_subagent` 检测，`SKILL.md` 明确规定子线程绝不跑 `budget.py`、不触发主控切换、不嵌套再派孙子线程。
- **零敏感数据追踪**：运行时缓存与切换审计日志统一放在 `.state/` 目录（已在 `.gitignore` 中忽略）。

## 目录结构

```text
t3-budget-router/
├── SKILL.md                           # 渐进式加载的动态委派规则
├── budget.py                          # 单次秒读额度 + 周压力路由 + 回合后置自动切换器
├── models.json                        # 角色模型映射与水位阈值配置
├── install.sh                         # 无损增量安装与一键卸载脚本
├── templates/
│   ├── t3-global-rule.md              # 仅在 T3CODE_THREAD_ID 下激活的全局门控规则
│   └── t3-settings.example.json       # T3 Code settings.json 参考配置
├── README.md                          # English documentation
├── README.zh-CN.md                    # 中文文档
└── LICENSE                            # MIT + NO CLAUDE 协议 (MITNC-1.0)
```

## 许可协议

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
