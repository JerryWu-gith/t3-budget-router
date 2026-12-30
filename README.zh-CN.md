# T3 Code Dynamic Budget Router

[English](README.md) · **简体中文**

在 [T3 Code](https://github.com/pingdotgg/t3code) 里同时使用 **Codex** 和 **Gemini** 时，主线程默认用 Codex Medium。小改动直接完成，遇到跨文件检索、长时间测试或复杂设计，再查两边的额度，决定把哪部分工作交给子线程。Gemini 通过 Antigravity 接入。

## 一条请求怎么处理

```mermaid
flowchart TD
    M["T3 Code 收到用户请求<br/>主用 Codex · Medium ⇄ 备用 Gemini · Medium<br/>短会话可在回合结束后自动切换"]
    M -->|"问答或已读文件的小改动"| I["主线程直接完成<br/>复用缓存"]
    M -->|"跨文件检索、测试或复杂设计"| B["budget.py<br/>查询两边的 5 小时和每周余量"]
    B --> D["T3 delegate_task<br/>按需派发子任务"]
    D --> S["代码检索 / 测试<br/>优先用 Gemini 轻量档<br/>返回少于 40 行结论"]
    D --> H["复杂设计 / 排障<br/>单次 High 推理"]
    D --> W["独立模块开发<br/>按两边余量分配"]
```

比如修一个失败的测试，主线程已经读过相关文件，改动又少于 30 行，就可以直接改。要是还得查遍仓库、反复跑测试，就让子线程处理日志，只带回文件位置、失败原因和验证结果。只有遇到难以判断的设计问题，才单独用一次 High 推理。

这样主线程能继续复用已有上下文（KV Cache），也不用在每次读文件、跑命令时都开 High。子线程完成分配的工作就结束，主线程负责整合结果。

## 怎么分配额度

[budget.py](budget.py) 同时看 **5 小时限流和 7 天周限额**。检索与测试优先用 Gemini 轻量档，Antigravity 进入红区时改用 Codex。单次 High 推理和独立模块开发按下表分配。

| Codex 状态 | 深度推理与独立开发交给谁 |
| --- | --- |
| 绿区 | Codex |
| 黄区 | 如果 Antigravity 在绿区，或双方都在黄区且 Antigravity 的消耗速度不高于 Codex，就用 Gemini。其余情况用 Codex。 |
| 红区 | Antigravity 未进入红区时用 Gemini。两边都在红区时保留 Codex。 |

### 什么时候切换主模型

分配子任务不会立即改变主模型。默认开启自动切换时，脚本会等当前回合结束、没有待处理任务后再切换。

- **Codex → Gemini** 需要 Codex 进入红区、Antigravity 未进入红区，且会话采样不超过 36 条消息。
- **Gemini → Codex** 需要 Codex 回到绿区、5 小时余量至少为 65%，且会话采样不超过 24 条消息。

超过对应条数时只给建议。快收尾时可以沿用当前模型，准备开始新模块时可以先写摘要再开新会话。如果问题依赖此前的讨论，可以在原会话里手动切回。

<details>
<summary>查看默认阈值和计算方法</summary>

以下规则按顺序判断，阈值可在 [models.json](models.json) 的 `policy` 中调整。

1. **红区**满足任一条件即可。5 小时余量 ≤ 5%，或余量 ≤ 12% 且距重置超过 25 分钟，或周余量 ≤ 8%。
2. **黄区**表示 5 小时用量 ≥ 55%，或综合消耗速度 ≥ 1.15。
3. 其余为**绿区**。无法读取配额时标记为 `unknown`。当前脚本判断 Antigravity 是否可接手红区任务时只排除红区，因此 `unknown` 也可能被选中。

消耗速度表示用量占比与已过时间占比的比值。例如，5 小时窗口过去一半、额度已用 60%，消耗速度就是 1.2。计算时，已过时间占比最低取 10%。周用量达到 30% 后，脚本取 5 小时消耗速度和周消耗速度 × 0.95 中较大的值。

</details>

## 安装

需要 macOS 或 Linux、Python 3.9+（只用标准库），以及已配置 Codex 和 Antigravity 的 T3 Code。请确保终端能找到 `t3` 和 `agy`（1.6+）。

```bash
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --all
```

完整安装会创建技能软链接，在 `~/.codex/AGENTS.md` 和 `~/.gemini/GEMINI.md` 中添加带标记的规则，并将规则链接到已有的 T3 Antigravity 配置目录。它还会修改两处设置，首次修改已有文件时会在旁边保留一份 `.pre-budget-router.bak` 备份。

- `~/.t3/userdata/settings.json` 会更新默认模型、备用模型和收藏，并允许读取配额。
- `~/.codex/config.toml` 中顶层的 `model_reasoning_effort` 如果是 `"high"`，会改成 `"medium"`。这项全局设置也会影响 T3 以外的 Codex 会话。

如果想保留原有设置，可以在仓库目录下按需选择一条命令。

```bash
./install.sh                       # 只安装技能链接和规则
./install.sh --with-t3-settings    # 另加 T3 设置
./install.sh --with-codex-medium   # 另改 Codex 推理档位
./install.sh --uninstall           # 移除链接和规则，保留 T3 和 Codex 设置
```

### 验证

```bash
python3 ~/.agents/skills/budget-router/budget.py --no-auto-switch
```

查看 JSON 中的 `codex_zone` 和 `antigravity_zone`，再核对 `recommended_targets` 推荐的子任务模型和 `main_switch` 给出的主线程决策。上面的命令不会安排切换。若 Antigravity 数据看起来过旧，可追加 `--refresh` 直接查询 `agy`。

## 更换模型

在 [models.json](models.json) 的 `roles` 中更新对应角色的 `provider`、`model`、`options` 和 `label`。同一模型用于多个角色时，记得逐项更新。要同步 T3 的默认模型、备用模型或收藏，在仓库目录运行 `./install.sh --with-t3-settings`。

| 用途 | Codex | Gemini |
| --- | --- | --- |
| 主线程和独立开发 | `primary_main` | `fallback_main` |
| 单次 High 推理 | `deep_reasoning_primary` | `deep_reasoning_offload` |
| 检索与测试 | `fast_scout_codex` | `fast_scout_offload` |

[SKILL.md](SKILL.md) 说明主线程如何使用推荐结果。[全局规则](templates/t3-global-rule.md) 只在 T3 Code 主线程触发，子线程不再分派任务。配额缓存、切换锁和切换记录保存在本地 `.state/`，Git 会忽略这个目录。

## 一次实际会话的记录

在一次 52 分钟的跨仓库会话里，主线程的 2,116,311 个输入 token 中有 2,051,429 个命中缓存（96.9%）。两个检索子任务合计执行了至少 26 次搜索和读取，分别返回 20 行和 26 行结论。那次通过 T3 查询双方配额约耗时 0.28 秒。实际耗时会随缓存和网络状况变化。

## 许可协议

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) © 2026 JerryWu-gith
