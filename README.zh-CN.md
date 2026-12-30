# T3 Code Dynamic Budget Router V2

**[English](README.md) | [简体中文](README.zh-CN.md)**

`MIT + NO CLAUDE (MITNC-1.0)` · `Python 3.9+ 零第三方依赖` · `T3 Code`

面向 [T3 Code](https://github.com/pingdotgg/t3code) 双订阅工作流（如 **ChatGPT Plus / Codex** + **Google AI Pro / Antigravity**）的轻量级、模型无关（Model-Agnostic）动态配额路由与上下文隔离组件。

## V2 路由策略

Astra Medium 默认主控。Codex 进入红区且 Gemini 配额可用时，短会话在回合结束后尝试切换至 Neon Medium。架构复核使用 Astra Medium 或 Carbon Medium，保护 Gemini 余量时可用 Neon Medium。路由器不会自动调高推理档位。手动选择的模型和其他客户端独立运行。

| 场景 | 优先选择 | 备选 |
|---|---|---|
| 独立小任务和小型检索 | Helium | Gemini 受保护时用 Luna，片段分析可用 Kimi |
| 大范围搜索、测试结果整理 | Helium | Gemini 额度紧张时使用 Kimi，可用时回退 Luna |
| 独立实现 | Astra Medium | Neon Medium |
| 两个订阅均耗尽 | 跳过不可用任务 | Kimi 仅分析筛选后的片段 |

配额按窗口 ID 精确匹配，过期数据不能触发回迁。单账号环境可用本地 Plus 近期事件补充 Codex 数据，Gemini 可回退到 agy CLI。缺少数据时标记为 unknown。短期余量不超过 5%、余量不超过 12% 且距离重置超过 25 分钟、周余量不超过 8% 时进入红区。Gemini 短期余量不超过 25% 或周余量不超过 20% 时优先留给主控，Carbon 需要至少 45% 短期余量。详见 [models.json](models.json)。

切换前按线程加锁，连续两次确认空闲，再复核回合、模型、配额和上下文。回合或模型变化会取消切换。切出和回迁分别限制在 36 和 24 条消息内，另检查已报告的 8 万上下文 Token 和 9.6 万字节消息样本上限。后台等待约 3 分钟，结果见 .state/switch-history.jsonl。最后一次检查与执行之间仍可能有新请求进入。通常在 Codex 绿区且余量至少 65% 时回迁。Gemini 进入红区时允许提前回到绿区或黄区的 Codex。

## 可选的 Kimi 兜底

设置 KIMI_CN_API_KEY 并在 .state/kimi.json 写入 `{"enabled":true}`。如需复用已有 Hermes 国内 API 密钥，显式设置 `{"enabled":true,"hermes_key":true}`。请勿提交密钥。删除本地覆盖文件即可停用。先按 [SKILL.md](SKILL.md) 预览，审核每行内容和路径后再加 --send 发给 Moonshot 国内接口。模式过滤无法保证识别所有敏感信息。

每次最多指定 200 个文件，筛选约 24 kB 片段，最多输出 1500 Token，并发上限 2。按请求字节数和输出上限预留估算费用，失败也保留记录。默认每日 2 元、每月 30 元，费率为规划假设，实际以平台账单为准。主控已无法启动回合时只能手动使用此助手。

## 统计与验证

在安装目录运行下列命令。预测按账户计算 15 和 30 分钟消耗速度，同一窗口至少需要相隔 5 分钟的快照。300 分钟是规划目标，实际续航取决于工作负载。独立报告使用 T3 本地 Codex v23 和 Antigravity v1 缓存，按会话 ID 归属并去重，跳过没有请求标识的记录。未匹配的数据可能来自其他客户端。请先刷新 T3 用量，升级后注意缓存结构变化。

```bash
python3 budget.py --no-auto-switch
python3 usage_report.py --since "$(date +%F)T00:00"
python3 -m unittest discover -s tests
```

## 部署指南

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

## 许可协议

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
