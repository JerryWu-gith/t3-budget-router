# T3 Code Dynamic Budget Router

**[English](README.md) | [简体中文](README.zh-CN.md)**

`MIT + NO CLAUDE (MITNC-1.0)` · `Python 3.9+ 零第三方依赖` · `T3 Code`

面向 [T3 Code](https://github.com/pingdotgg/t3code) 双订阅工作流（如 **ChatGPT Plus / Codex** + **Google AI Pro / Antigravity**）的轻量级、模型无关（Model-Agnostic）动态配额路由与上下文隔离组件。

系统以极简三件套（`budget.py`、`SKILL.md`、`models.json`）替代静态多角色编排与常驻 MCP 工具注册。所有具体模型标识均收敛在 `models.json` 中作为唯一真源（Single Source of Truth），后续模型代际升级仅需调整单一配置文件，无需改动路由逻辑、规则文本或架构文档。

---

## 1. 背景与设计约束

在单一基础订阅下进行长时间工程开发时，5 小时滚动速率限制往往在窗口中期即被耗尽。主要消耗来源有三类结构性开销：

1. **全程高强度推理开销**：主会话长期保持最高推理档位时，大量机械性工具调用（仓库检索、目录枚举、常规修改、日志排查）同样承受高额推理 Token 消耗，而真正需要深度推理的决策点占比极低。
2. **回合内跨供应商切换损耗**：不同供应商的服务端 KV Cache 物理隔离。流式输出期间变更线程配置会中断事件流，频繁跨供应商切换则会导致重复的冷启动上下文预填充（Cold Prefill）。
3. **常驻多 Agent 上下文污染**：固定多角色循环在主会话中累积大量内部协商文本，同时加速两个配额池消耗且信噪比偏低。

### 设计目标

- **前缀缓存局部性（Prompt Cache Locality）**：主控线程稳定运行在均衡推理档位，热上下文内的小改动原地完成。
- **推理强度与工具循环解耦（Reasoning Effort Decoupling）**：仅在关键架构与疑难排障节点派发单轮高强度推理调用，避免全程高档位开销。
- **一次性上下文隔离（Ephemeral Context Isolation）**：将高噪音检索与冗长测试循环隔离至用完即焚的叶子节点，并强制压缩返回长度（`<40` 行）。
- **零常驻 Schema 开销**：以按需执行的标准库脚本替代常驻 MCP Server。
- **单一真源角色抽象（Single-Source Role Abstraction）**：代码、Skill、全局规则与架构文档仅引用逻辑角色；具体模型 ID 仅存在于 `models.json`。

### 实测基线数据

以下数据采集自 T3 Code 内一次 52 分钟的多仓库真实工程会话：

| 指标 | 实测结果 |
| :--- | :--- |
| **主线程前缀缓存命中率** | **`96.9%`**（`2,051,429` 缓存命中 / `2,116,311` 总输入 Token） |
| **双端配额查询延迟** | **`~0.28s`** 冷启动（单次调用 `t3 usage limits`；超过 15 分钟未刷新时回退 `agy usage --json`） |
| **上下文隔离压缩效果** | 两次探针子任务执行 **26+ 次检索/读取**，仅回传 **20 行与 26 行**精确 `file:line` 结论 |
| **常驻 MCP Schema 开销** | **`0` Token** |

---

## 2. 系统架构

`budget-router` 通过逻辑角色（主力主控、备用主控、快速探针节点、高阶推理节点、隔离实现节点）抽象供应商与模型。跨供应商的主控变更由独立的回合后置脱离进程执行，确保仅在当前回合进入静止状态（`idle` / `completed`）后发起配置更新。

```mermaid
flowchart TD
    U["用户请求"] --> T3["T3 Code ($T3CODE_THREAD_ID)"]
    T3 --> M1["主力主控 (均衡档位)"]
    T3 -.->|"回合后置脱离切换器"| M2["备用主控 (均衡档位)"]
    M1 <-->|"仅在回合 idle/completed 后执行"| M2

    M1 -->|"小改动 (<30 行) / 热上下文"| T0["T0: 主线程内联执行"]
    M1 -->|"高复杂度 / 陌生仓库 / 高噪音循环"| B["budget.py (~0.28s 标准库)"]
    M2 -->|"高复杂度 / 陌生仓库 / 高噪音循环"| B

    B --> L1["t3 usage limits (双池同步读取)"]
    B --> L2["回退: agy usage --json (快照超 15 分钟)"]
    B --> L3["t3 thread show (当前供应商 / 消息数 / is_subagent)"]

    B --> T1a["T1a: 快速探针节点 (返回上限 <40 行)"]
    B --> T1b["T1b: 高阶推理节点 (单轮高强度)"]
    B --> T2["T2: 隔离实现节点 (可选 git worktree)"]
```

### 动态执行拓扑

| 拓扑态 | 触发条件 | 对应逻辑角色 | 效率机制 |
| :--- | :--- | :--- | :--- |
| **`T0` 内联执行** | 常规问答、热上下文内 `<30` 行改动 | 当前主控线程 | 跳过 `budget.py` 与委派，最大化 KV Cache 复用 |
| **`T1a` 上下文隔离** | 全仓检索、读取 `>4` 个陌生文件、长日志测试/构建循环 | `scout_or_dirty_loop` | 在隔离上下文吸收原始噪音，仅回传 `<40` 行 `file:line` 结论 |
| **`T1b` 单轮高阶推理** | 架构权衡、并发/状态机设计、跨层根因分析 | `deep_architecture` | 将高强度推理收敛为单次受控调用，剥离工具循环开销 |
| **`T2` 隔离实现** | 边界清晰、可独立验收的子模块（可选 `isolation: "worktree"`） | `isolated_implementation` | 将可独立交付的实现工作分流至压力更低的配额池 |
| **`T3` 主控重配置** | 主池进入红区，或重置后恢复至绿区（`>=65%`） | `fallback_main` / `primary_main` | 短会话回合后自动切换；长会话提供按阶段划分的迁移建议 |

---

## 3. 双窗口配速控制（5h + 7d）

订阅配额同时受 **5 小时短周期速率窗口** 与 **7 天周配额包络** 约束。`budget.py` 对双窗口进行联合评估，避免短期分流提前耗尽周配额：

```text
pressure_5h     = 已用 5h 比例 / max(0.10, 已过 5h 时间比例)
pressure_weekly = 已用周比例   / max(0.10, 已过周时间比例)
effective_p     = max(pressure_5h, 0.95 * pressure_weekly)   # 当周已用比例 >= 30% 时生效
```

### 水位状态机

- **绿区（Green）**：主力主控处理内联工作，`T1b` 路由至主池高阶推理角色，`T1a` 路由至快速探针角色。
- **黄区（Yellow）**：主控继续保留在主池以维持前缀缓存局部性；仅当备用池处于绿区或其综合压力 `effective_p` 不高于主池时，才将 `T1b` 与 `T2` 卸载至备用池。
- **红区（Red）**：主池 5h 余量 `<=12%` 且距重置 `>25` 分钟（或余量 `<=5%`）时，派生后台脱离进程（`start_new_session=True`）轮询 `t3 thread show --messages 0 --json`，待回合静止后对 `<=36` 条消息的会话执行 `t3 thread configure` 切换至 `fallback_main`；更长会话输出交接建议而非强制冷重灌。
- **重置回迁（Failback）**：当缓存时间戳满足 `now >= resetsAt` 时自动按 `100%` 可用配额归一化。在备用主控会话中检测到主池恢复至绿区（余量 `>=65%`）时：
  - `<=24` 条消息的会话在当前回合结束后自动切回 `primary_main`；
  - `>24` 条消息的长会话根据任务阶段输出单行括号建议（收尾阶段保留当前模型 / 新模块阶段摘要重开 / 强依赖长历史难题原地切回）。

---

## 4. 部署指南

### 前置依赖

- macOS 或 Linux，**Python 3.9+**（纯标准库，无第三方依赖）
- [T3 Code](https://github.com/pingdotgg/t3code)（`t3` 命令位于 `PATH`）
- 已在 T3 Code 内配置 **Codex** 与 **Antigravity**（`agy` CLI v1.6+）

### 一键完整安装（幂等）

```bash
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
~/.agents/skills/budget-router/install.sh --all
```

`install.sh --all` 会无损执行以下操作：
1. 将技能目录软链至 `~/.codex/skills/budget-router` 与 `~/.gemini/config/skills/budget-router`。
2. 使用 `<!-- BEGIN T3-BUDGET-ROUTER --> ... <!-- END T3-BUDGET-ROUTER -->` 标记块增量写入 `~/.codex/AGENTS.md` 与 `~/.gemini/GEMINI.md`（保留已有其他规则），写入 `~/.gemini/config/rules/t3-budget-router.md`，并软链至现有 T3 Antigravity 配置目录。
3. 读取 `models.json` 并无损合入 `~/.t3/userdata/settings.json`（同步默认/备用模型、角色收藏夹与 `usageAccess: "allowed"`，首次修改自动生成 `.pre-budget-router.bak` 备份）。
4. 将 `~/.codex/config.toml` 顶层的 `model_reasoning_effort` 由 `"high"` 更新为 `"medium"`（首次修改自动生成 `.pre-budget-router.bak` 备份）。

### 按需安装与卸载

```bash
# 仅安装技能软链与全局规则（不修改 T3 与 Codex 配置文件）
~/.agents/skills/budget-router/install.sh

# 按需启用配置合并
~/.agents/skills/budget-router/install.sh --with-t3-settings
~/.agents/skills/budget-router/install.sh --with-codex-medium

# 干净卸载（完整保留其他 AGENTS.md / GEMINI.md 规则及 T3 配置）
~/.agents/skills/budget-router/install.sh --uninstall
```

### 运行验证

```bash
python3 ~/.agents/skills/budget-router/budget.py
```

正常情况下在 `0.2–0.3s` 内返回包含 `codex_zone`、`antigravity_zone`、`recommended_targets` 与 `main_switch` 的 JSON。传入 `--refresh` 可强制绕过 T3 缓存并直接调用 `agy usage --json`。

---

## 5. 配置管理与模型平滑演进

### 单文件模型升级

`models.json` 是唯一绑定具体供应商与模型 ID 的配置文件。`budget.py`、`SKILL.md`、全局规则以及 `install.sh` 均不包含任何硬编码模型版本号。

当未来发布新一代模型时：
1. 仅需更新 [`models.json`](models.json) 中对应逻辑角色的 `provider`、`model`、`options` 与 `label`。
2. 若变更了 `primary_main` 或 `fallback_main`，重新执行 `~/.agents/skills/budget-router/install.sh --with-t3-settings` 以同步 T3 Code 默认配置与收藏夹。

无需修改脚本代码、Agent 规则或本架构文档。

### 当前参考角色映射（`models.json`）

以下为仓库当前附带的基准映射示例（随模型迭代仅需更新 `models.json`）：

| 逻辑角色键 | 职责说明 | 当前基准供应商 / 模型 | 参数选项 |
| :--- | :--- | :--- | :--- |
| `primary_main` | 默认主力主控 | `codex` / `gpt-6.3-astra` | `reasoningEffort: "medium"` |
| `fallback_main` | 备用主控与 `T2` 卸载节点 | `antigravity` / `gemini-4-neon-medium` | — |
| `deep_reasoning_primary` | `T1b` 单轮高阶推理（主池） | `codex` / `gpt-6.3-astra` | `reasoningEffort: "high"` |
| `deep_reasoning_offload` | `T1b` 单轮高阶推理（备用池） | `antigravity` / `gemini-4-carbon-high` | — |
| `fast_scout_offload` | `T1a` 快速探针与测试循环节点 | `antigravity` / `gemini-helium-medium` | — |
| `fast_scout_codex` | 备用池红区时的 `T1a` 回退节点 | `codex` / `gpt-6-luna` | — |

常用调度阈值（位于 [`models.json`](models.json) 的 `policy` 节点）：`yellow_pressure_threshold` (`1.15`)、`yellow_used_pct` (`55.0`)、`weekly_yellow_used_pct` (`30.0`)、`weekly_pressure_weight` (`0.95`)、`red_remaining_pct` (`12.0`)、`t3_agy_max_stale_secs` (`900.0`)、`auto_failback_max_messages` (`24`)、`auto_failover_max_messages` (`36`)。

---

## 6. 安全边界与目录结构

- **严格限定 T3 作用域**：全局规则依赖 `T3CODE_THREAD_ID` 门控，独立运行的 `codex` / `agy` 会话不受影响。
- **防递归派单保护**：`budget.py` 检测 `is_subagent`，`SKILL.md` 禁止子任务执行路由器、切换线程或嵌套派生子任务。
- **运行状态隔离**：缓存快照、切换锁与审计日志（`switch-history.jsonl`）均存放于 `.state/`（已加入 `.gitignore`）。

```text
t3-budget-router/
├── budget.py                          # 单次配额读取、压力路由与后置切换器
├── models.json                        # 逻辑角色绑定与调度阈值的唯一真源
├── SKILL.md                           # 模型无关的动态路由执行手册
├── install.sh                         # 无损增量安装/卸载脚本（读取 models.json）
├── templates/
│   ├── t3-global-rule.md              # 仅在 T3CODE_THREAD_ID 下生效的规则模板
│   └── t3-settings.example.json       # 供应商 usageAccess 参考配置
├── README.md                          # English documentation
├── README.zh-CN.md                    # 中文文档
└── LICENSE                            # MIT + NO CLAUDE License (MITNC-1.0)
```

## 许可协议

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
