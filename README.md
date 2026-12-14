# 算力调度局 · fleet-router

一套**多机算力调度规则**：几台电脑各管一件事，按「本地模型 → 订阅 CLI → 云端订阅 → 按量付费」分档派活，
一个任务只有一个写手，一个动作只有一个执行主机；跨机长期记忆只进**唯一中枢**，不各存一份。

> 同一笔 token 花在哪台机器上都记在同一本账上。
> **把活挪到另一台机器并不省钱**，省钱来自：① 一次做对 → ② 少做无用功 → ③ 再做快。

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

## 视频

`video/算力调度局-口播.mp4` —— 61 秒竖版 1080×1920，讲清四档通道和三条硬规矩。

重新生成（跨设备可用，无本机硬编码路径）：

```bash
python3 skills/fleet-router/scripts/gen_video.py --out /tmp/fleet-video
# 依赖自动探测；也可显式指定：
python3 skills/fleet-router/scripts/gen_video.py \
  --out /tmp/fleet-video \
  --ffmpeg /path/to/ffmpeg --ffprobe /path/to/ffprobe \
  --browser /path/to/chrome --voice Tingting
```

依赖：macOS `say` 中文音色（Tingting，缺失自动回退 Meijia/Sinji）+ ffmpeg/ffprobe + 任一 Chromium 内核浏览器（Edge/Chrome/Brave，可用 `FLEET_BROWSER` 覆盖）+ node（`NODE` 覆盖）。
截图用的 `render.mjs` 已随仓库自包含，不再依赖外部目录。

## 装上就能用

```bash
git clone https://github.com/<你的账号>/fleet-router.git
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

## 文件

```
skills/fleet-router/
  SKILL.md              完整规则（四档通道、任务排序、防重复、共享记忆、落地六步）
  scripts/route.py      派活判定器
  scripts/mem_hub.py    多机共享记忆客户端（连唯一中枢，零依赖）
  scripts/gen_video.py  口播视频生成（自动探测依赖，跨设备可用）
  scripts/render.mjs    截图渲染器（随仓库自包含）
examples/
  STATUS.md             机器状态表模板
  machines.example.json 机器表模板
```

## 纪律

- 机器表里**不要写真实 IP、账户名、密钥**，只写角色和能力。
- 发布类操作永远只在一台机器上做，那台机器持有发布锁。
- 每周复盘三个问题：订阅额度用掉多少？有没有任务被两台机器各跑过？哪类活返工最多？

## 出处

本仓库与视频地址：`github.com/WOOFEAST/fleet-router`

## License

MIT
