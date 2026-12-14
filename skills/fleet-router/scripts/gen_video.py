#!/usr/bin/env python3
"""生成「算力调度局」口播视频：脚本 → 配音 → 画面 → 合成 1080×1920。

依赖：macOS `say`（中文 Tingting）、ffmpeg、Chrome（出图）。
用法：
    python3 gen_video.py --out ../video
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
W, H = 1080, 1920

# ---------------------------------------------------------------- 口播脚本
SCENES = [
    {
        "chapter": "算力调度局",
        "title": "四台电脑\n谁干活？",
        "bullets": ["一套能照着抄的多机调度规则", "github.com/WOOFEAST/fleet-router"],
        "say": "手里有几台电脑，每台都装了模型，那一个任务到底该派给谁？这套规则我已经开源了，仓库同时挂在视频下方。",
    },
    {
        "chapter": "第一档 · 本地模型",
        "title": "L0\n本地模型",
        "bullets": ["改名 / 摘要 / 分类 / OCR", "零成本，步骤明确才给它"],
        "say": "第一档，本地模型。只接机械活：批量改名、摘要、分类、识别图片。实测七B模型写文案，会写超长，还会编造原文没有的事实。",
    },
    {
        "chapter": "第二档 · 订阅 CLI",
        "title": "L1\n订阅 CLI",
        "bullets": ["包月订阅，按周清零", "文案初稿：84 秒一条"],
        "say": "第二档，订阅制命令行。包月的额度按周清零，不按量计费。实测写一条一百二十字的文案，八十四秒，质量稳定。",
    },
    {
        "chapter": "第三档 · 人工协作",
        "title": "L2\n云端订阅",
        "bullets": ["长文 / 方案评审 / 报价口径", "10–30 分钟，要人点一下"],
        "say": "第三档，云端订阅机器人，适合长文和方案评审，十分钟到半小时，要人在旁边点一下。",
    },
    {
        "chapter": "第四档 · 按量付费",
        "title": "L3\n按量付费",
        "bullets": ["编排 / 代码 / 发布决策", "前面都不合格时的兜底"],
        "say": "第四档，按量付费的强模型。它负责编排、写代码、发布决策，也是前面几档都做不好时的兜底。",
    },
    {
        "chapter": "三条硬规矩",
        "title": "别让两台\n同时干",
        "bullets": ["一个任务一个写手", "一个动作一个执行主机", "任务卡带 ID 和三态"],
        "say": "光分档还不够，还有三条硬规矩：一个任务只能有一个写手，一个动作只能在一台机器上做，任务卡必须带编号和状态。",
    },
    {
        "chapter": "真实代价",
        "title": "143 万\ntoken 白烧",
        "bullets": ["06:00 失败，17:30 又来一遍", "两炉都白烧，零产出"],
        "say": "我们踩过的坑很直接：早上六点那台失败了，下午五点半另一台又跑了一遍，结果一百四十三万输入token白烧，什么都没产出。",
    },
    {
        "chapter": "一句话",
        "title": "不用就是\n零成本",
        "bullets": ["订阅按周清零，别硬凑任务", "能让合适的模型一次做对，最省"],
        "say": "最后一句：订阅额度按周清零，但不用就是零成本，硬凑任务反而亏。能让合适的模型一次做对，才是最省。",
    },
]

FPS = 25
END_PAD = 0.35
CDP_PORT = 9440

# ---- 依赖探测（跨设备可部署：不硬编码任何本机绝对路径）----------------------
# 浏览器：优先环境变量 FLEET_BROWSER，否则按常见安装路径探测 Edge/Chrome/Chromium/Brave。
_BROWSER_CANDIDATES = [
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/usr/bin/microsoft-edge", "/snap/bin/chromium",
]


def _which(*names: str) -> str:
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return ""


def _find_browser() -> str:
    env = os.environ.get("FLEET_BROWSER")
    if env and Path(env).exists():
        return env
    for c in _BROWSER_CANDIDATES:
        if Path(c).exists():
            return c
    return _which("msedge", "microsoft-edge", "google-chrome", "chromium",
                  "chromium-browser", "brave-browser", "brave")


NODE = _which("node")  # 仍可被 NODE 环境变量覆盖（见 main）
RENDER_MJS = Path(os.environ.get("RENDER_MJS", str(ROOT / "render.mjs")))


def _pick_voice() -> str:
    """选一个可用的中文 say 音色：优先 Tingting，缺失回退 Meijia/Sinji。"""
    try:
        have = {ln.split()[0] for ln in run(["say", "-v", "?"]).stdout.splitlines()
                if ln.strip() and ("zh_CN" in ln or "zh_TW" in ln or "zh_HK" in ln)}
    except Exception:
        have = set()
    for v in ("Tingting", "Meijia", "Sinji", "Eddy", "Flo"):
        if v in have:
            return v
    return "Tingting"  # 兜底，交给 say 报错


def start_browser(out: Path, browser: str) -> subprocess.Popen:
    prof = out / "_browser_profile"
    shutil.rmtree(prof, ignore_errors=True)
    proc = subprocess.Popen([browser, "--headless", "--no-sandbox", "--disable-gpu",
                             "--no-first-run", "--no-default-browser-check",
                             f"--user-data-dir={prof}", f"--remote-debugging-port={CDP_PORT}",
                             "--hide-scrollbars", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(24):
        time.sleep(0.5)
        try:
            run(["curl", "-sf", "-m", "2", f"http://127.0.0.1:{CDP_PORT}/json/version"], check=True)
            return proc
        except Exception:
            continue
    proc.kill()
    raise SystemExit("浏览器无头 CDP 没起来，可设 FLEET_BROWSER 指向可用的 Chromium 内核浏览器")




CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#05070a}
.card{position:relative;width:1080px;height:1920px;overflow:hidden;color:#f3efe7;
  font-family:"PingFang SC","Hiragino Sans GB",-apple-system,sans-serif;
  background:
    radial-gradient(900px 620px at 84% -8%, rgba(217,164,91,.20), transparent 62%),
    radial-gradient(820px 700px at 4% 108%, rgba(96,124,163,.18), transparent 60%),
    linear-gradient(162deg,#0c0f14 0%,#131822 48%,#1a1f29 100%);}
.card::after{content:"";position:absolute;inset:0;pointer-events:none;
  background-image:radial-gradient(rgba(255,255,255,.045) 1px, transparent 1px);
  background-size:28px 28px;opacity:.45}
.inner{position:relative;z-index:2;height:100%;padding:120px 88px 140px;display:flex;flex-direction:column}
.serif{font-family:"Songti SC","STSong","Noto Serif SC",serif}
.top{display:flex;justify-content:space-between;align-items:baseline;
  font-family:"SF Mono",Menlo,monospace;font-size:26px;letter-spacing:.2em;color:#8d96a1;
  padding-bottom:26px;border-bottom:1px solid rgba(243,239,231,.13)}
.top b{color:#d9a45b;font-weight:400}
.chapter{margin-top:56px;font-family:"SF Mono",Menlo,monospace;font-size:30px;
  letter-spacing:.22em;color:#d9a45b}
.title{margin-top:34px;font-size:104px;line-height:1.18;letter-spacing:.02em;white-space:pre-line}
.rule{width:132px;height:6px;background:#d9a45b;margin:52px 0 0}
.bullets{margin-top:56px;display:flex;flex-direction:column;gap:30px}
.b{font-size:42px;line-height:1.45;color:#e7e1d6;display:flex;gap:20px}
.b:before{content:"";width:14px;height:14px;background:#d9a45b;margin-top:26px;flex:0 0 14px}
.foot{margin-top:auto;font-family:"SF Mono",Menlo,monospace;font-size:24px;color:#7d8792;letter-spacing:.08em}
"""


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def tts(text: str, out: Path, voice="Tingting", rate=210) -> None:
    aiff = out.with_suffix(".aiff")
    r = run(["say", "-v", voice, "-r", str(rate), "-o", str(aiff), text])
    if r.returncode != 0 or not aiff.exists():
        raise SystemExit(f"say 失败：{r.stderr[:200]}")
    r = run([str(FFMPEG), "-y", "-i", str(aiff), "-ar", "44100", "-ac", "2", str(out)])
    aiff.unlink(missing_ok=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg 转码失败：{r.stderr[-400:]}")


def probe_dur(path: Path) -> float:
    r = run([str(FFPROBE), "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)])
    return float(r.stdout.strip())


def make_html(scene: dict, idx: int, total: int, out: Path) -> None:
    bullets = "".join(f'<div class="b">{b}</div>' for b in scene["bullets"])
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head>
<body><div class="card"><div class="inner">
  <div class="top"><span><b>算力调度局</b> · FLEET ROUTER</span><span>{idx:02d} / {total:02d}</span></div>
  <div class="chapter">{scene["chapter"]}</div>
  <div class="title serif">{scene["title"]}</div>
  <div class="rule"></div>
  <div class="bullets">{bullets}</div>
  <div class="foot">github.com/WOOFEAST/fleet-router</div>
</div></div></body></html>"""
    out.write_text(html, encoding="utf-8")


def shot(html: Path, png: Path, node: str) -> None:
    """用无头浏览器 CDP 截整屏。"""
    r = run([node, str(RENDER_MJS), "--html", str(html), "--out", str(png.parent),
             "--selector", ".card", "--port", str(CDP_PORT)])
    if r.returncode != 0:
        raise SystemExit(f"截图失败：{(r.stderr or r.stdout)[-400:]}")
    produced = png.parent / ".png"   # render.mjs 用元素 id 命名，我们的卡片没有 id
    if produced.exists():
        produced.replace(png)
    elif not png.exists():
        raise SystemExit(f"截图没产出：{png}")


def main() -> int:
    global FFMPEG, FFPROBE
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build_video"))
    ap.add_argument("--ffmpeg", default="")
    ap.add_argument("--ffprobe", default="", help="ffprobe 路径；默认取 ffmpeg 同级 ffprobe，再回退 PATH")
    ap.add_argument("--browser", default="", help="覆盖自动探测的浏览器路径（等价 FLEET_BROWSER）")
    ap.add_argument("--voice", default="", help="macOS say 中文音色名，默认 Tingting（缺失时自动回退 Meijia/Sinji）")
    a = ap.parse_args()

    browser = a.browser or os.environ.get("FLEET_BROWSER") or _find_browser()
    if not browser:
        raise SystemExit("找不到可用浏览器，请设 FLEET_BROWSER=/path/to/chrome")
    node = os.environ.get("NODE") or NODE
    if not node:
        raise SystemExit("找不到 node，请设 NODE=/path/to/node 或加入 PATH")
    if not RENDER_MJS.exists():
        raise SystemExit(f"缺少 render.mjs：{RENDER_MJS}")

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cands = [a.ffmpeg] if a.ffmpeg else []
    cands += [shutil.which("ffmpeg") or ""]
    FFMPEG = next((c for c in cands if c and Path(c).exists()), None)
    if not FFMPEG:
        raise SystemExit("找不到 ffmpeg，用 --ffmpeg 指定")
    FFPROBE = a.ffprobe
    if not FFPROBE:
        FFPROBE = str(Path(FFMPEG).with_name("ffprobe"))
        if not Path(FFPROBE).exists():
            FFPROBE = shutil.which("ffprobe") or ""
    if not FFPROBE or not Path(FFPROBE).exists():
        raise SystemExit("找不到 ffprobe，用 --ffprobe 指定")

    voice = a.voice or _pick_voice()
    print(f"浏览器：{browser}")
    print(f"node：{node}")
    print(f"ffmpeg：{FFMPEG}")
    print(f"音色：{voice}")
    browser_proc = start_browser(out, browser)

    segs, meta = [], []
    for i, sc in enumerate(SCENES):
        wav = out / f"a{i:02d}.wav"
        png = out / f"s{i:02d}.png"
        html = out / f"s{i:02d}_frame.html"
        print(f"[{i+1}/{len(SCENES)}] {sc['chapter']}", flush=True)
        tts(sc["say"], wav, voice)
        make_html(sc, i + 1, len(SCENES), html)
        shot(html, png, node)
        dur = probe_dur(wav) + END_PAD
        segs.append((png, wav, dur))
        meta.append({"i": i, "chapter": sc["chapter"], "start": sum(s[2] for s in segs[:-1]),
                     "dur": round(dur, 2), "say_len": len(sc["say"])})
        print(f"    {dur:.2f}s / {len(sc['say'])} 字", flush=True)

    # 逐段合成后拼接（每段一张定帧图 + 对应配音）
    parts = []
    for i, (png, wav, dur) in enumerate(segs):
        part = out / f"p{i:02d}.mp4"
        r = run([FFMPEG, "-y", "-loop", "1", "-i", str(png), "-i", str(wav),
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "23",
                 "-r", str(FPS), "-t", f"{dur:.3f}",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                 "-vf", "scale=1080:1920", "-shortest", str(part)])
        if r.returncode != 0 or not part.exists():
            raise SystemExit(f"第 {i} 段合成失败：{r.stderr[-500:]}")
        parts.append(part)

    lst = out / "parts.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
    final = out / "算力调度局-口播.mp4"
    r = run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c", "copy", "-movflags", "+faststart", str(final)])
    if r.returncode != 0:
        raise SystemExit(f"拼接失败：{r.stderr[-500:]}")

    total = probe_dur(final)
    meta_all = {"total": round(total, 2), "scenes": meta, "file": final.name}
    (out / "meta.json").write_text(json.dumps(meta_all, ensure_ascii=False, indent=2), encoding="utf-8")
    for p in parts:
        p.unlink(missing_ok=True)
    browser_proc.terminate()
    print(f"\n成片：{final}  {total:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
