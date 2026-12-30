# T3 Code Budget Router

[English](README.md) · [简体中文](README.zh-CN.md) · [MITNC-1.0](LICENSE)

在 [T3 Code](https://github.com/pingdotgg/t3code) 中保持一个主控会话。推理、架构设计和已有上下文中的修改都由主控完成。大范围检索或反复测试会产生大量无关输出时，才临时委派，并只带回必要证据。

支持 macOS 和 Linux，使用 Python 3.9+ 标准库，无需常驻服务。Kimi 为可选付费兜底，默认关闭。

## 架构与决策

```mermaid
flowchart TD
    A["一个活跃的主控会话"] --> B{"隔离执行能节省 Token 或时间吗？"}
    B -->|否| C["主控直接完成"]
    B -->|是| D["检查两个订阅的配额"]
    D --> E{"有可用订阅吗？"}
    E -->|有| F["Helium 或 Luna"]
    F --> G["单次临时执行或多个独立任务并行"]
    E -->|无| H["重新判断能否直接完成"]
    H -->|仅限安全片段| I["可选 Kimi API"]
    H -->|可以本地处理| C
    G --> J["返回精简证据，结束临时上下文"]
    I --> J
    J --> K["主控验证并整合"]
    C --> K
    subgraph Handoff["回合结束后独立复核"]
        direction LR
        P["Astra Medium"] -->|Codex 红区且 Gemini 可用| Q["Neon High"]
        Q -->|Codex 恢复| P
    end
    K -.-> Handoff
```

默认**原地执行**。先估算交代任务、重复读取和验收结果的成本。能省下上下文时采用**临时隔离**，只有相互独立且确实能节省时间的任务才**并行执行**。主控决定是否委派，程序只返回可用模型和并发上限，无需凑满数量。

| Codex | Gemini | 临时执行 |
|---|---|---|
| 绿区 | 绿区 | 默认 Helium |
| 绿区 | 黄区 | Luna |
| 黄区 | 绿区 | Helium |
| 黄区 | 黄区 | 选择综合压力较低的一方，相同时用 Helium |
| 仅一个订阅可用 | — | 使用该订阅的轻量模型 |
| 两个订阅均不可用 | — | 优先本地处理，必要时用 Kimi 分析已审核片段 |

绿区和黄区可用。跳过红区、未知和明确排除的提供方。双绿时，如果 Gemini 短期余量不超过 25% 或周余量不超过 20%，优先用 Luna 保护备用主控。默认最多并行两个任务。只有双绿、未触发保护且预测无预警时才允许三个。Kimi 路径每次只允许一个任务。

**主控切换**独立于临时任务。Codex 进入红区且 Gemini 可用时，程序安排回合结束后切换。通常在 Codex 恢复绿区且余量达到 65% 时回迁。Gemini 进入红区时可提前回到绿区或黄区的 Codex。Neon High 仅供主控接管。

后台进程按线程加锁，连续两次确认空闲，再核对回合、模型、配额和上下文，执行后回读模型确认。等待约三分钟后超时。长会话仅提示交接，默认切出上限 36 条消息，回迁上限 24 条，同时检查已报告的 8 万上下文 Token 和 9.6 万字节消息样本。最后一次核对与切换之间仍可能有新请求进入。两次检查之间没有常驻监控。

## 安装

先在 T3 Code 中配置 Codex 和 Antigravity，确认账号支持 [models.json](models.json) 中的模型。本机需要可用的 `t3` 和 `agy` 命令。

```sh
git clone https://github.com/JerryWu-gith/t3-budget-router.git ~/.agents/skills/budget-router
cd ~/.agents/skills/budget-router
./install.sh --with-t3-settings
python3 budget.py --no-auto-switch
```

已有仓库可执行 `git pull --ff-only`，重新运行安装脚本，再新建 T3 会话加载规则。不带参数时只安装技能软链和托管规则。加 `--with-t3-settings` 会合并默认模型、备用模型、收藏和用量访问设置，首次修改前备份。加 `--all` 还会把全局 Codex 的 High 默认值改为 Medium。使用 `--uninstall` 移除托管规则和技能软链，保留 T3 设置。

## 精简输出

```json
{"execution_target":{"providerInstanceId":"antigravity","model":"gemini-helium-medium"},"max_parallel":2,"main_switch":"keep_current"}
```

只有对象类型的目标才原样交给 T3 的 `delegate_task`。字符串 `"kimi"` 表示可用本地助手，空值表示不委派。若有 `append_notice` 则显示一次。原先读取 `recommended_targets` 的集成需改用单个目标。调用细节见 [SKILL.md](SKILL.md)。

```sh
python3 budget.py --verbose --no-auto-switch
python3 budget.py --exclude antigravity
python3 usage_report.py --since "$(date +%F)T00:00"
python3 -m unittest discover -s tests
```

同一回合中，每个失败的提供方加一次 `--exclude`，重选时不会重复安排主控切换。`--refresh` 可绕过 Antigravity 缓存。短期余量不超过 5%、余量不超过 12% 且距离重置超过 25 分钟、周余量不超过 8%，任一满足即进入红区。程序拒绝过期快照，单账号安装可用本地 Plus 近期事件补充数据。

续航预测使用同一账户在 15 和 30 分钟窗口内、相隔至少 5 分钟的样本。300 分钟是规划目标，实际续航取决于负载。独立报告将 T3 线程与本地 Codex 和 Antigravity 缓存匹配，按请求 ID 去重。未匹配项可能来自其他客户端，缺少标识的记录会跳过。缓存格式可能变化。本地状态和切换记录保存在 `.state/`。

## 可选 Kimi 兜底

设置环境变量 `KIMI_CN_API_KEY` 并在 `.state/kimi.json` 写入 `{"enabled":true}`。若要明确复用本机 Hermes 国内 API 密钥，可写入 `{"enabled":true,"hermes_key":true}`。删除覆盖文件即可停用。请勿提交密钥。

```sh
python3 ~/.agents/skills/budget-router/kimi.py --match 'failure' tests/example.py
```

从项目根目录指定相对路径，先逐行审核预览内容和路径，确认适合发给 Moonshot 国内接口后才加 `--send`。过滤器不能识别所有敏感信息。助手不能改文件或接管主控。当主控已无法启动回合时，只能手动调用助手。

每次最多指定 200 个文件，筛选约 24 kB 片段，最多输出 1500 Token。默认每日和每月估算上限分别为 2 元和 30 元。失败请求也保留预估费用，实际扣费以平台账单为准。
