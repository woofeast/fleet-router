#!/usr/bin/env python3
"""fleet-router · 任务派活判定器（离线可用，零依赖）

给它一句任务描述和一份机器表，它告诉你：该走哪一档、派给哪台、为什么。

    python3 route.py "把 200 个文件按日期重命名"
    python3 route.py "写今天的口播稿，120 字" --machines machines.example.json
    python3 route.py --init-machines > machines.json     # 生成配置模板

判定顺序：先看活的性质定档（L0/L1/L3），再看机器能力筛执行主机。
退出码：0 有建议 / 1 无匹配机器 / 2 参数错
"""
from __future__ import annotations

import argparse
import json
import re
import sys

# ---- 活的性质 → 档位 -------------------------------------------------------
# 记住一条：关键词只用来定"能不能交给小模型",不是用来决定"必须用谁"。
MECHANICAL = [
    "重命名", "改名", "批量替换", "格式化", "整理目录", "归档", "去重",
    "摘要", "总结成", "分类", "分个类", "打标签", "过滤", "提取", "抽取",
    "ocr", "识别图片", "截图", "读图", "识图", "图片识别", "看图", "图片", "转换格式", "转码", "压缩", "解压", "批处理",
    "统计", "计数", "排序", "生成清单", "表格", "转个码", "拉取", "下载",
]
CREATIVE = [
    "写稿", "文案", "口播", "脚本", "标题", "创意", "扩写", "润色",
    "评审", "点评", "方案", "提案", "取名", "宣传",
]
JUDGEMENT = [
    "决策", "权衡", "选型", "架构", "判断", "比较哪个", "该不该",
    "排查", "调试", "debug", "查错", "定位问题", "根因",
    "代码", "重构", "改代码", "发布", "上线", "部署", "写个脚本", "写脚本", "脚本实现",
]
VISION = [
    "图片", "图像", "截图", "读图", "照片", "视觉", "识别图中", "看图", "OCR", "ocr",
    "图纸", "CAD", "cad", "工程图", "视频帧",
]
TOOL = [
    "工具", "tool", "JSON", "json", "结构化", "函数", "API", "api", "调用接口", "字段",
]
HEAVY = [
    "35B", "35b", "重推理", "重活", "复杂推理", "深度分析", "长文档", "长篇", "多页",
    "多文档", "长上下文", "结构化抽取", "合同", "报告全文", "全书", "论文", "CAD", "cad", "工程图",
]

TIERS = {
    "L0": ("本地已装模型", "机械活：步骤明确、可校验、不需要权衡"),
    "L1": ("订阅制 CLI", "创作活：要一次成型的文字产出，且订阅额度按周清零"),
    "L2": ("云端订阅机器人", "重型创作/评审：可以让人点一下，10 分钟以上"),
    "L3": ("按量计费强模型", "判断活：编排、代码、发布决策，或前述都不合格时的兜底"),
}


def classify(task: str) -> tuple[str, str, list[str]]:
    """返回 (档位, 理由, 命中的关键词)。"""
    t = task.lower()
    hit = lambda words: [w for w in words if w.lower() in t]

    j, c, m = hit(JUDGEMENT), hit(CREATIVE), hit(MECHANICAL)
    t_hits = hit(TOOL)

    # 判断活优先级最高：宁可多花钱也别让弱模型决定方向
    if j:
        return "L3", TIERS["L3"][1], j
    # 机械活先于创作活判定："命名/替换/转码"这类具体动作比"写作"更明确
    if m and not c:
        return "L0", TIERS["L0"][1], m
    # 短工具/结构化任务交给本地工具模型；复杂工具循环会命中上面的判断活
    if t_hits and not c:
        return "L0", "工具/结构化任务：可交本地工具模型", t_hits
    if c:
        # 创作活默认 L1；明确提到"评审/方案/提案"且篇幅大时升 L2
        if [w for w in c if w in ("评审", "点评", "方案", "提案")]:
            return "L2", TIERS["L2"][1], c
        return "L1", TIERS["L1"][1], c
    # 认不出：默认 L3（保守：宁可多花一点，也别交给人看不懂的结果）
    return "L3", "未命中任何特征，保守升级到 L3", []


def local_model_need(task: str) -> tuple[str, str]:
    """L0 子类型：heavy / vision / tools / mechanical。"""
    t = task.lower()
    hit = lambda words: next((w for w in words if w.lower() in t), "")
    for need, words in (("heavy", HEAVY), ("vision", VISION), ("tools", TOOL)):
        h = hit(words)
        if h:
            return need, h
    h = hit(MECHANICAL)
    return "mechanical", h or "default"


def pick_local_model(machine: dict, task: str):
    """在机器的 models 列表里挑一个角色匹配的模型。"""
    models = machine.get("models") or []
    if isinstance(models, dict):
        models = [{"id": k, "name": k, "roles": v if isinstance(v, list) else []} for k, v in models.items()]
    need, why = local_model_need(task)
    match = next((m for m in models if need in (m.get("roles") or [])), None)
    if match:
        return match, need, why, True
    fallback = next((m for m in models if "mechanical" in (m.get("roles") or [])), models[0] if models else None)
    return fallback, need, why, False


def pick_machine(machines: list[dict], tier: str, task: str) -> list[dict]:
    """按档位挑执行主机。返回按优先级排好的候选列表。"""
    need = {
        "L0": ("local_models", True),
        "L1": ("subscription_cli", True),
        "L2": ("subscription_bot", False),   # 可以派给有客户端的机器，人工触发
        "L3": (None, False),                  # 任意机器，优先指挥机
    }[tier]

    lm_need = local_model_need(task)[0] if tier == "L0" else ""
    out = []
    for m in machines:
        if not m.get("enabled", True):
            continue
        score, why = 0, []
        key = need[0]
        if key and m.get(key):
            score += 10
            why.append(f"具备 {key}")
        if key and not m.get(key) and need[1]:
            continue                          # 硬性要求不满足，直接排除
        if tier == "L0" and m.get("role") == "compute":
            score += 8
            why.append("算力机（本地模型）")
        if lm_need and m.get("models"):
            ms = m.get("models") or []
            if isinstance(ms, dict):
                ms = [{"roles": v if isinstance(v, list) else []} for v in ms.values()]
            roles = [r for x in ms for r in (x.get("roles") or [])]
            if lm_need in roles:
                score += 6
                why.append(f"具备 {lm_need} 本地模型")
        if m.get("role") == "commander":
            score += 5
            why.append("指挥机（方便验收）")
        if m.get("always_on"):
            score += 3
            why.append("常驻")
        if m.get("publish_lock"):
            score += 4
            why.append("持有发布锁")
        if "windows" in task.lower() and m.get("os") == "windows":
            score += 8
            why.append("Windows 专属活")
        if m.get("ram_gb") and m["ram_gb"] >= 16:
            score += 1
            why.append(f"{m['ram_gb']}GB 内存宽裕")
        out.append({**m, "_score": score, "_why": why})
    out.sort(key=lambda x: -x["_score"])
    return out


INIT = {
    "_note": "复制成 machines.json 后按实际改。不要写真实 IP / 账户 / 密钥。",
    "machines": [
        {"name": "笔记本", "os": "macos", "role": "commander", "enabled": True,
         "local_models": False, "subscription_cli": False, "always_on": False, "ram_gb": 8},
        {"name": "常驻机", "os": "macos", "role": "producer", "enabled": True,
         "local_models": True, "subscription_cli": False, "always_on": True,
         "publish_lock": True, "ram_gb": 8,
         "models": [
             {"id": "deepseek-r1:7b", "name": "deepseek-r1:7b", "roles": ["mechanical"],
              "speed": "slow", "note": "常驻机 8GB 小模型；只做轻量兜底，不写长文"},
         ]},
        {"name": "算力机", "os": "windows", "role": "compute", "enabled": True,
         "local_models": True, "subscription_cli": True, "subscription_bot": True,
         "always_on": True, "ram_gb": 32,
         "models": [
             {"id": "gemma3:4b-dsh", "name": "gemma3 4B", "roles": ["mechanical"],
              "speed": "fast", "note": "机械活最快；不带 thinking"},
             {"id": "qwen3:4b-dsh", "name": "Qwen3-4B", "roles": ["tools", "mechanical"],
              "speed": "fast", "note": "Qwen3-4B 本地·工具；短任务 think:false"},
             {"id": "qwen3-vl:8b-dsh", "name": "Qwen3-VL-8B", "roles": ["vision", "tools"],
              "speed": "medium", "note": "Qwen3-VL-8B 本地·视觉工具；截图/OCR/读图"},
             {"id": "qwen36-35b-uncensored:dsh", "name": "Qwen3.6-35B",
              "roles": ["heavy", "vision", "tools"], "speed": "slow",
              "note": "Qwen3.6-35B 本地·重；CPU、22GB、串行、慢，最后手段；用完 stop"},
         ]},
        {"name": "备用节点", "os": "windows", "role": "worker", "enabled": False,
         "local_models": False, "subscription_cli": False, "always_on": False, "ram_gb": 16},
    ],
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("task", nargs="?", default="")
    ap.add_argument("--machines", default="", help="机器表 json；不给就用内置示例")
    ap.add_argument("--init-machines", action="store_true", help="输出机器表模板")
    a = ap.parse_args()

    if a.init_machines:
        print(json.dumps(INIT, ensure_ascii=False, indent=2))
        return 0
    if not a.task.strip():
        print("给一句任务描述，例如：python3 route.py \"把这批日志摘要成一张表\"", file=sys.stderr)
        return 2

    tier, reason, hits = classify(a.task)
    machines = INIT["machines"]
    if a.machines:
        try:
            machines = json.load(open(a.machines, encoding="utf-8"))["machines"]
        except Exception as e:
            print(f"机器表读不了：{e}", file=sys.stderr)
            return 2

    cands = pick_machine(machines, tier, a.task)
    name, desc = TIERS[tier]

    print(f"任务：{a.task}")
    print(f"档位：{tier} · {name}")
    print(f"理由：{reason}")
    if hits:
        print(f"命中：{'、'.join(hits)}")
    print()
    if not cands:
        print("执行主机：没有可用机器 —— 补齐硬性条件，或降版到 L3 用指挥机跑。")
        return 1
    print("执行主机（按优先级）：")
    for m in cands[:3]:
        why = "；".join(m["_why"]) or "兜底候选"
        print(f"  {m['name']:<8} 分数 {m['_score']:<3} {why}")
    if tier == "L0":
        top = cands[0]
        if top.get("models"):
            model, need, why, matched = pick_local_model(top, a.task)
            if model:
                label = model.get("name") or model.get("id")
                phase = "，按角色匹配" if matched else "，无匹配角色时回退"
                print(f"本地模型建议：{label}（{need}；{why}{phase}）")
                note = model.get("note") or ""
                if need == "heavy" or model.get("speed") == "slow":
                    print("注意：重模型在 CPU 上慢，必须串行；跑完 stop/卸载，不要和 4B/VL 同时压。")
                elif note:
                    print(f"模型说明：{note}")
        else:
            print("本地模型建议：机器表未登记 models；按实际已装模型选择。")
    print()
    print("提醒：开跑前先在 STATUS.md 把该机改成 running <任务ID>，跑完改回 idle。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
