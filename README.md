# 算力调度局 · fleet-router

一套**多机算力调度规则**：几台电脑各管一件事，按「本地模型 → 订阅 CLI → 云端订阅 → 按量付费」分档派活，
一个任务只有一个写手，一个动作只有一个执行主机；跨机长期记忆只进**唯一中枢**，不各存一份。

> 同一笔 token 花在哪台机器上都记在同一本账上。
> **把活挪到另一台机器并不省钱**，省钱来自：① 一次做对 → ② 少做无用功 → ③ 再做快。

## 它解决两个问题

1. **跨设备、跨系统**：macOS、Windows、笔记本接入同一个虚拟局域网后可以互相下命令、执行任务；共享算力，也共享一份长期记忆。
2. **多模型分档调度，省 token**：本地模型、包月订阅 CLI、云端订阅机器人、按量计费强模型各有所长；本仓库给出判定规则和 `route.py` 判定器，按任务性质选档，再按机器表选执行主机，避免重复调用。

## 工具栈

| 组件 | 用什么 |
|---|---|
| 网络 | **Tailscale**（虚拟局域网；节点之间直连或经中继） |
| 共享记忆 | **mneme 的 `dsh-mneme-serve`**（HTTP + Bearer token，一个中枢、多个客户端） |
| 本地模型 | **Ollama**（或 llama.cpp）；Lenovo 示例：Qwen3-4B / Qwen3-VL-8B / Qwen3.6-35B |
| 订阅 CLI | 例如 **Grok Build CLI**（包月、按周清零） |
| 云端模型 | DSH 里的模型 / 你的 API |
| 调度与执行 | **DSH + SSH**（跨机执行命令、写文件、跑任务） |

> 对得上这张表，就适合按这套规则部署；缺哪一项，看“优缺点与边界”。

## 这个仓库解决什么问题

多机环境最常见的四笔浪费：

| 浪费 | 现象 | 规矩 |
|---|---|---|
| 同一件事被两台机器各跑一遍 | 一台 06:00 失败，另一台 17:30 又来一遍，两炉都白烧 | 任务卡 + STATUS 三态，同一卡只许一个 `running` |
| 请了干不了的模型 | 本地 4B/7B 写文案，写超长还编造事实，只能返工 | 机械活才给本地模型 |
| 为了让"额度不用就亏"去灌数据 | 订阅按周清零，硬凑任务 | 不用就是 0 成本，硬用是负收益 |
| 每台机器各存一份记忆 | 三台机器三份账，对不上还互相打架 | 只写唯一中枢（`mem_hub.py` → dsh-mneme-serve） |

实测代价：一次"两台机器各跑一遍"白烧 **143 万输入 token、零产出**。

## 四档通道

| 档 | 通道 | 成本 | 实测速度 | 适合 |
|---|---|---|---|---|
| **L0** | 本地已装模型（Ollama / llama.cpp） | 0 | 4B–8B：快；35B：CPU 慢 | 改名、摘要、分类、OCR、短工具/截图；35B 只做长文/重活 |
| **L1** | 订阅制 CLI（如 Grok Build CLI 的订阅 OAuth） | **0 增量**（包月周清零） | 问答 9–17s；120 字文案约 84s | 文案初稿、评审、创意扩写 |
| **L2** | 云端订阅机器人 / 人工协作队列 | 0 增量 | 10–30 min（人在环） | 长文、方案评审、报价口径 |
| **L3** | 按量计费强模型 | 按 token | 快 | 编排、工具循环、代码、发布决策 |

**为什么不把文案交给本地模型**——实测：

| 机器 | 模型 | 写 60 字口播 |
|---|---|---|
| 8GB Mac | 7B | 30s / 291 tok，**写超长且编造原文没有的事实** |
| Windows | 4B | 125s / 1644 tok，中文输出损坏 |

### 计费方式（“不用就是零成本”说的是订阅额度）

| 类型 | 怎么计费 | “不用就是零成本”指什么 |
|---|---|---|
| 本地模型 | 已装在机器上，调用不按 token 收费 | 不用也不花钱 |
| 订阅额度（包月/按周清零） | 周期内固定费用，过期清零 | 不用不退，也不会再额外收费；硬凑任务只会浪费时间、拉低质量 |
| 云端订阅机器人 / 人工 | 0 增量（人点一下） | 不用不花钱，但需要人工 |
| 按量计费 | 按 token 收费 | 不调用不扣费，用一次扣一次；只留给判断、代码、发布决策 |

总规则：机械活不上付费模型；任务只有一个写手；动作只在一台机器执行；能一次做对就少返工。

## 本地模型池 + Agent Teams（2026-12-16 增补）

### 算力机本地模型（Lenovo 示例）

| Ollama tag | DSH 显示名 | 能力 | 定位 |
|---|---|---|---|
| `qwen3:4b-dsh` | Qwen3-4B 本地·工具 | 文本 + 工具 | 短工具/结构化任务 |
| `qwen3-vl:8b-dsh` | Qwen3-VL-8B 本地·视觉工具 | 文本 + 视觉 + 工具 | 截图/OCR/读图 |
| `qwen36-35b-uncensored:dsh` | Qwen3.6-35B 本地·重（视觉/工具） | 文本 + 视觉 + 工具 | 长文/重活；CPU 慢，22GB，串行，最后手段 |
| `gemma3:4b-dsh` | gemma3:4b-dsh（备用机械） | 文本 + 视觉 | 机械活最快（可选） |

`route.py` 现在会给出“本地模型建议”：

```bash
python3 skills/fleet-router/scripts/route.py "识别这张截图里的文字" --machines examples/machines.example.json
#   档位：L0 · 本地已装模型
#   执行主机：算力机
#   本地模型建议：Qwen3-VL-8B（vision）
```

注意：
- Qwen3 系列短任务要显式 `think:false`（示例 provider 已设 `reasoningEfforts: false`）；否则可能先自言自语再空答。
- 35B 在这台算力机上是 CPU 推理，22GB，98K context；一次只跑一个模型，用完 `ollama stop qwen36-35b-uncensored:dsh`，不要和 4B/VL 同时压。

### 四机分工（示例）

| 机器 | 角色 | 用法 |
|---|---|---|
| mac-air | 指挥 / Agent Teams Lead | DSH、`route.py`、任务板、ledger；8GB，不跑大模型 |
| 算力机（Lenovo） | 本地模型池 + 共享记忆 + 知识库 | Qwen3-4B / VL-8B / 35B；`dsh-mneme-serve`；Grok shim |
| laptop | GPU 爆发 | RTX 4060：`gpt-oss:20b` / `qwen3-vl:8b`；家庭窗口内 |
| mini | 24h 常驻 / cron / relay | `deepseek-r1:7b`；定时与转发 |

**共享的是长期记忆/知识库（mneme hub），不是物理内存池**：四台电脑的 RAM/显存各自独立；这里共享的是模型推理入口、远程执行能力和长期记忆。

### Agent Teams

- DSH 的 Agent Teams 是**会话级**：新会话默认关闭；在根 Session 的模型与推理等级菜单选 **使用智能体团队**，或在 profile 里设 `agent-team.defaultEnabled: true`。示例配置已设置。
- 队友是 continuable subagent，共享同一工作目录和任务板；**不是远程成员**。跨机算力通过 DSH 远程 provider、SSH 或车队脚本调用。
- 子代理可选模型由 `subagent-model-selection-settings.allowedModels` 控制；示例把 Lenovo 三个模型给了队友。Lead 仍可使用默认强模型。
- 团队任务板/消息不是长期记忆；最终结论写 mneme hub。
- 35B 重活只能串行，不要让两个队友同时调用；一个任务仍然只有一个写手。

DSH profile 的完整示例见 [examples/dsh-provider.example.yml](examples/dsh-provider.example.yml)：复制到 `~/.dsh/profiles/desktop/cordis.patch.yml`（或合并 `providers`），重启 DSH 后新会话可见。**当前已打开的会话不会热加载新模型。**

## 视频

`video/算力调度局-口播.mp4` —— **192.5 秒**竖版 1080×1920，**16 个场景**。开场用固定封面，内容按“它解决什么问题 → 跨设备实测 → 工具栈 → 四档通道与计费逻辑 → 共享记忆 → 优缺点与适用环境 → 开源地址”展开；实测结果以终端卡片呈现。

- **固定封面**：`video/cover-fixed.webp`（原图 1536×1024）+ `video/cover-fixed-vertical.png`（9:16）
- **配音**：本片口播使用 AI每日快递 的 Kokoro 柔和女声（`zf_xiaoxiao`，speed 1.18）；口播稿在 `skills/fleet-router/video/script.json`
- **配图**：15 张场景配图（3D / 动漫 / 手绘风格）由 DSH Images（Qwen/Qwen-Image）生成 + 1 张固定封面（9:16 适配），在 `skills/fleet-router/video/assets/`
- **过场**：每页图做慢速推拉（Ken Burns），场景间淡入淡出

重新生成（跨设备可用，无本机硬编码路径）：

```bash
# 用自己的配音（s00.wav…s14.wav），或省略 --audio-dir 用系统 say
python3 skills/fleet-router/scripts/gen_video.py --out /tmp/fleet-video --audio-dir /path/to/audio
python3 skills/fleet-router/scripts/gen_video.py --out /tmp/fleet-video --voice Tingting
```

依赖：ffmpeg/ffprobe + 任一 Chromium 内核浏览器（Edge/Chrome/Brave，`FLEET_BROWSER` 覆盖）+ node（`NODE` 覆盖）+ 可选 macOS `say` 中文音色。截图用的 `render.mjs` 已随仓库自包含。

## 装上就能用

```bash
git clone https://github.com/woofeast/fleet-router.git
# 或 SSH
git clone git@github.com:woofeast/fleet-router.git
cp -R fleet-router/skills/fleet-router ~/.dsh/skills/
# 把机器表/DSH provider 示例也放进已安装的 skill（SKILL.md 会引用 examples/）
mkdir -p ~/.dsh/skills/fleet-router/examples
cp -R fleet-router/examples/. ~/.dsh/skills/fleet-router/examples/
```

之后在 DSH 里说「这个任务该派给哪台机器 / 共享记忆 / 记忆中枢」就会触发。

要做“指挥机直接调 Lenovo 本地模型 + Agent Teams”，再把 `examples/dsh-provider.example.yml` 合并进 `~/.dsh/profiles/desktop/cordis.patch.yml`，重启 DSH；当前已打开的会话不会热加载新模型。

## 命令

```bash
cd skills/fleet-router/scripts

python3 route.py "把 200 个文件按日期重命名"
#   档位：L0 · 本地已装模型
#   执行主机：算力机
#   本地模型建议：gemma3 4B（mechanical）

python3 route.py "写今天的口播稿，120 字"
#   档位：L1 · 订阅制 CLI
#   执行主机：算力机

python3 route.py --init-machines > machines.json   # 生成机器表模板
python3 route.py "…" --machines machines.json      # 用自己的机器表

# 多机共享记忆（连唯一中枢 dsh-mneme-serve）
export FLEET_MEM_HUB=http://<中枢tailnet地址>:8792
export FLEET_MEM_TOKEN=<bearer token>
python3 mem_hub.py status                        # 中枢健康/记忆数
python3 mem_hub.py search "<关键词>"             # 跨机搜索
python3 mem_hub.py add project "某决策" "内容"   # 写一条
python3 mem_hub.py doc /abs/path/report.md "标题" "摘要"  # 登记文档指针
```

脚本零依赖、离线可用，判定逻辑全在 `route.py` 开头的三张关键词表里，按自己的活改就行。

## 实测（2026-12-14）

| 项 | 结果 |
|---|---|
| 三台不同系统机器在线 | macOS 15.7.9 arm64 + 两台 Windows 11 ✅ |
| 跨机执行命令 | mini / lenovo / laptop ✅ |
| 跨机调用远端本地模型 | mini deepseek-r1:7b，lenovo gemma3:4b（7.0s）✅ |
| 订阅 CLI 调用 | Grok CLI via shim（40.8s）✅ |
| 跨机读取共享记忆 | mac-air 写入，mini 搜到同一条 ✅ |
| 四档判定器 route.py | L0 / L1 / L2 / L3 用例通过 ✅ |

> 这些是视频里出现的实测项；没有实测的能力不写进视频。L2/L3 的“按时段订阅/按量”调用需要你自己的账号和客户端，本仓库负责判定与规则。

## 实测（2026-12-16 增补）

| 项 | 结果 |
|---|---|
| `route.py` 本地模型建议 | 机械→gemma3 4B、视觉→Qwen3-VL-8B、工具→Qwen3-4B、重活→Qwen3.6-35B；4 类用例通过 ✅ |
| 车队 `dispatch.py`（本仓库未包含）自动选型 | 机械/视觉/工具/重活/判断 5 类用例通过；`probe` 显示 Lenovo 4 个 worker READY ✅ |
| Lenovo 模型实际推理 | **未测**：35B 当时被 Lenovo 本机 DSH 占用；本轮先交付配置、稍后再测，未打断当前任务 |
| Agent Teams 队友 | 当前会话已开 Team；队友完成共享任务：laptop GPU `gpt-oss:20b` 230s / 6107MB / 答案 6（输出英文，`?` 编码问题待修）；mini 远端 DSH 20.1s / 答案 2 ✅ |
| 共享记忆 | Lenovo 中枢 0.18.1、11 条；status / search 通过 ✅ |
| DSH 新 provider / 默认团队模式 | 配置写入且 YAML 校验通过；**重启 DSH 后生效**；当前会话未热加载 |
| laptop GPU `qwen3-vl:8b` | 测试长时间不返回，已中止并清理残留 runner；不作为可用结论 |

> 说明：本轮只更新规则/配置/DSH profile，未重新渲染口播视频。Lenovo 的 Qwen3-4B / Qwen3-VL-8B / Qwen3.6-35B 推理测试需要在 Lenovo 上的 35B DSH 任务结束后再跑；命令见 `examples/machines.example.json` 与上文“本地模型池”一节。

## 优缺点与适合环境

### 优点

- 跨系统、跨网络：一个虚拟局域网里，macOS 和 Windows 可以互相执行任务。
- 省 token：四档规则 + 判定器，机械活不上付费模型；任务卡/状态防止重复执行。
- 共享记忆：长期记忆只认一个中枢，本机写入，另一台能搜到。
- 本地模型池：算力机上的 Qwen3-4B（工具）、Qwen3-VL-8B（视觉）、Qwen3.6-35B（重活）都能被 `route.py` 建议并被 DSH 远程 provider 选择。
- 多智能体：DSH Agent Teams 让多个子代理共享任务板；子代理可选 Lenovo 本地模型，Lead 继续用强模型。
- 轻量：`route.py`、`mem_hub.py` 只用 Python 标准库；35B 等本地模型由算力机自己跑。
- 不绑定模型厂商：本地、订阅 CLI、云端、按量计费都可以接。

### 缺点与边界

- 每台机器要自己接入网络并配好 SSH / 命令通道，首次配置有成本。
- 本地 4B/8B 只适合机械/工具/视觉；35B 重活在 CPU 上慢、占 22GB、必须串行；文案、选题、判断、发布仍要升档。
- 云端模型与订阅 CLI 需要你自己准备账号和密钥。
- 它是规则与判定器，不绑定具体执行器；实际调用由 DSH/agent 或你的脚本完成。
- Agent Teams 是**单进程**协作：队友共享同一工作目录，不是远程成员；跨机算力要经过远程 provider/SSH/车队脚本。新加 provider 和“默认团队模式”需要重启 DSH 才生效。
- 35B 与 4B/VL 不要同时压算力机；不要让两个队友同时调用 35B。
- 共享记忆需要一台常开中枢；中枢离线时记忆接口会报错（这是故意的，避免静默写本地副本）。
- 共享的是长期记忆/知识库，不是把四台机器的物理 RAM 合成一个内存池。
- 不适合：单机、零配置、企业级高可用/SLA、要求开箱即用的全自动平台。

### 适合什么环境

- 有 2 台以上电脑，至少一台常开；
- 系统混用（macOS / Windows），会用 Tailscale 或类似虚拟局域网，愿意使用命令行或 DSH；
- 有重复性任务，按规则分派带来的 token 节省有意义；
- 想给几台机器共用一份长期记忆；
- 想用 DSH Agent Teams 让多个子代理分工，并让子代理使用不同的本地模型。

## 文件

```
skills/fleet-router/
  SKILL.md              完整规则（四档通道、任务排序、防重复、共享记忆、计费逻辑、优缺点）
  scripts/route.py      派活判定器（含本地模型建议）
  scripts/mem_hub.py    多机共享记忆客户端（连唯一中枢，零依赖）
  scripts/gen_video.py  口播视频生成（自动探测依赖，跨设备可用）
  scripts/render.mjs    截图渲染器（随仓库自包含）
  video/script.json     16 场口播与终端证据（随 SKILL 安装，可直接重新生成视频）
  video/assets/         15 张场景配图 + 固定封面 9:16
examples/
  STATUS.md             机器状态表模板
  machines.example.json 机器表模板（含本地模型角色）
  dsh-provider.example.yml  Lenovo 远端 provider + Agent Teams 配置模板
video/
  cover-fixed.webp      固定封面原图（1536×1024）
  cover-fixed.png
  cover-fixed-vertical.png  固定封面 9:16（1080×1920）
  算力调度局-口播.mp4
  meta.json
```

> `examples/` 在安装时复制到 `~/.dsh/skills/fleet-router/examples/`；仓库根的 `examples/` 是源文件。

## 纪律

- 机器表里**不要写真实 IP、账户名、密钥**，只写角色和能力。
- 发布类操作永远只在一台机器上做，那台机器持有发布锁。
- 每周复盘三个问题：订阅额度用掉多少？有没有任务被两台机器各跑过？哪类活返工最多？

## 出处

本仓库与视频地址：`github.com/woofeast/fleet-router`

## 免费开放测试

目前免费开放测试，欢迎大家下载试用、测评和提 Issue；博主会跟进并改进。

更多 AI 工具与实测内容，欢迎关注「AI每日快递」。

## License

MIT
