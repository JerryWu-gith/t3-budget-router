# T3 Code Budget Router

[English](README.md) · **简体中文** · [MITNC-1.0](LICENSE)

为 [T3 Code](https://github.com/pingdotgg/t3code) 提供跨订阅的模型路由。主控保留完整上下文，按需把大范围检索、测试循环等任务交给临时实例，只接收精简结果，减少重复读取和无关输出占用的 Token。

<p align="center">
  <img src="docs/architecture-zh.svg" width="46%" alt="系统架构：单个主控，订阅优先，API 兜底">
  <img src="docs/decision-zh.svg" width="46%" alt="执行决策：原地完成、临时隔离或按需并行">
</p>

## 执行与切换

- **原地执行**是默认选择。主控负责推理、架构设计和验收。已有上下文足够时，直接完成任务。
- **临时委派**只在能节省上下文或时间时启用。独立任务可并行，通常最多两个，额度充足时最多三个。完成后不再沿用临时上下文。
- **主控切换**由程序在回合结束后复核。Codex 进入红区且 Gemini 可用时，Astra Medium 切至 Neon High。Codex 恢复绿区且余量达到 65% 时通常会切回。长会话只提示交接。

## 配额分区算法

每个订阅分别计算 5 小时窗口和周窗口的消耗压力。压力为 1 表示额度消耗与时间进度一致。计算时将已过时间的占比下限设为 10%，避免刚开窗时比值过大。

```text
窗口压力 = 已用额度占比 ÷ max(已过时间占比, 10%)
综合压力 = 周额度已用不足 30% 时，取 5 小时压力
         = 周额度已用达到 30% 时，取 max(5 小时压力, 0.95 × 周压力)
```

按下表从上到下判定，满足任一条件即可。缺少可信配额数据时标记为未知，跳过该订阅。

| 分区 | 默认条件 | 临时任务如何分配 |
|---|---|---|
| 🔴 红区 | 5 小时余量 ≤ 5%，或余量 ≤ 12% 且距重置 > 25 分钟，或周余量 ≤ 8% | 跳过该订阅 |
| 🟡 黄区 | 综合压力 ≥ 1.15，或 5 小时已用 ≥ 55% | 优先另一绿区订阅。双黄时选压力较低的一方，平局选 Helium |
| 🟢 绿区 | 以上均未命中 | 双绿时优先 Helium。若 Gemini 短期余量 ≤ 25% 或周余量 ≤ 20%，改用 Luna |

例如，5 小时内刚过 1 小时就消耗了 30% 的额度，压力为 `30% ÷ 20% = 1.5`。即使还剩 70%，也会进入黄区。此时若 Codex 为绿区、Gemini 为黄区，临时任务交给 Luna，主控保持不变。

两个订阅都不可用时，优先本地处理。可选的 Kimi API 仅用于分析经审核的文本片段，默认关闭。

## 快速开始

需要 macOS 或 Linux、Python 3.9+，以及已在 T3 Code 配置的 Codex 和 Antigravity。确保 `t3` 和 `agy` 命令可用。

```sh
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --with-t3-settings
```

安装脚本会更新托管规则，并合并 T3 的模型、收藏和用量访问设置。只安装规则和技能链接可运行 `./install.sh`。新建 T3 会话加载规则。

[模型与阈值](models.json) · [路由实现](budget.py) · [执行规则](SKILL.md) · [安装与卸载](install.sh)
