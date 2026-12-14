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
| 本地模型 | **Ollama**（或 llama.cpp） |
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
| **L0** | 本地已装模型（Ollama / llama.cpp） | 0 | 4B–7B：30s 起 | 改名、摘要、分类、OCR、格式转换 |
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
```

之后在 DSH 里说「这个任务该派给哪台机器 / 共享记忆 / 记忆中枢」就会触发。

## 命令

```bash
cd skills/fleet-router/scripts

python3 route.py "把 200 个文件按日期重命名"
#   档位：L0 · 本地已装模型
#   执行主机：常驻机（具备 local_models；常驻）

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

## 优缺点与适合环境

### 优点

- 跨系统、跨网络：一个虚拟局域网里，macOS 和 Windows 可以互相执行任务。
- 省 token：四档规则 + 判定器，机械活不上付费模型；任务卡/状态防止重复执行。
- 共享记忆：长期记忆只认一个中枢，本机写入，另一台能搜到。
- 轻量：`route.py`、`mem_hub.py` 只用 Python 标准库；中枢可选。
- 不绑定模型厂商：本地、订阅 CLI、云端、按量计费都可以接。

### 缺点与边界

- 每台机器要自己接入网络并配好 SSH / 命令通道，首次配置有成本。
- 本地模型只适合机械活；文案、选题、判断要升档。
- 云端模型与订阅 CLI 需要你自己准备账号和密钥。
- 它是规则与判定器，不绑定具体执行器；实际调用由 DSH/agent 或你的脚本完成。
- 共享记忆需要一台常开中枢；中枢离线时记忆接口会报错（这是故意的，避免静默写本地副本）。
- 不适合：单机、零配置、企业级高可用/SLA、要求开箱即用的全自动平台。

### 适合什么环境

- 有 2 台以上电脑，至少一台常开；
- 系统混用（macOS / Windows），会用 Tailscale 或类似虚拟局域网，愿意使用命令行或 DSH；
- 有重复性任务，按规则分派带来的 token 节省有意义；
- 想给几台机器共用一份长期记忆。

## 文件

```
skills/fleet-router/
  SKILL.md              完整规则（四档通道、任务排序、防重复、共享记忆、计费逻辑、优缺点）
  scripts/route.py      派活判定器
  scripts/mem_hub.py    多机共享记忆客户端（连唯一中枢，零依赖）
  scripts/gen_video.py  口播视频生成（自动探测依赖，跨设备可用）
  scripts/render.mjs    截图渲染器（随仓库自包含）
  video/script.json     16 场口播与终端证据（随 SKILL 安装，可直接重新生成视频）
  video/assets/         15 张场景配图 + 固定封面 9:16
examples/
  STATUS.md             机器状态表模板
  machines.example.json 机器表模板
video/
  cover-fixed.webp      固定封面原图（1536×1024）
  cover-fixed.png
  cover-fixed-vertical.png  固定封面 9:16（1080×1920）
  算力调度局-口播.mp4
  meta.json
```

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
