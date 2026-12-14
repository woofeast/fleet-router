#!/usr/bin/env python3
"""生成「算力调度局」口播视频：脚本 → 配音 → 画面 → 动画 → 合成 1080×1920。

依赖：macOS `say`（中文音色）或外部配音目录、ffmpeg/ffprobe、Chrome 内核浏览器、node。
用法：
    python3 gen_video.py --out /tmp/fleet-video
    python3 gen_video.py --out /tmp/fleet-video --audio-dir /tmp/audio
    python3 gen_video.py --out /tmp/fleet-video --ffmpeg ... --ffprobe ... --browser ...

`--audio-dir` 里放 s00.wav、s01.wav…… 即可用任意 TTS 的配音（口播稿来自
video/script.json，配图来自 video/assets/）。没有 `--audio-dir` 时用系统 `say`。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]


def _default_script() -> str:
    """优先用随 SKILL 安装的 video/script.json；兼容仓库根目录 video/ 的旧布局。"""
    for p in (ROOT.parent / "video" / "script.json", REPO_ROOT / "video" / "script.json"):
        if p.exists():
            return str(p)
    return str(ROOT.parent / "video" / "script.json")


W, H = 1080, 1920
FPS = 25
END_PAD = 0.55
XFADE = 0.45

# ---- 依赖探测（跨设备可部署：不硬编码任何本机绝对路径）----------------------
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
    return "Tingting"


NODE = _which("node")  # 仍可被 NODE 环境变量覆盖（见 main）
RENDER_MJS = Path(os.environ.get("RENDER_MJS", str(ROOT / "render.mjs")))
CDP_PORT = int(os.environ.get("FLEET_CDP_PORT", "9455"))

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#05070a}
.card{position:relative;width:1080px;height:1920px;overflow:hidden;color:#f3efe7;
  font-family:"PingFang SC","Hiragino Sans GB",-apple-system,sans-serif;background:#05070a}
.bg{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:.92}
.shade{position:absolute;inset:0;
  background:linear-gradient(180deg,rgba(5,7,10,.94) 0%,rgba(5,7,10,.72) 20%,rgba(5,7,10,.20) 44%,rgba(5,7,10,.45) 66%,rgba(5,7,10,.96) 100%)}
.shade-cover{position:absolute;inset:0;
  background:linear-gradient(180deg,rgba(5,7,10,.80) 0%,rgba(5,7,10,0) 15%,rgba(5,7,10,0) 85%,rgba(5,7,10,.94) 100%)}
.inner{position:relative;z-index:2;height:100%;padding:86px 80px 94px;display:flex;flex-direction:column}
.serif{font-family:"Songti SC","STSong","Noto Serif SC",serif}
.top{display:flex;justify-content:space-between;align-items:baseline;
  font-family:"SF Mono",Menlo,monospace;font-size:24px;letter-spacing:.18em;color:#9aa3ad;
  padding-bottom:22px;border-bottom:1px solid rgba(243,239,231,.15)}
.top b{color:#d9a45b;font-weight:400}
.kicker{margin-top:44px;font-family:"SF Mono",Menlo,monospace;font-size:28px;
  letter-spacing:.20em;color:#d9a45b}
.title{margin-top:26px;font-size:92px;line-height:1.14;letter-spacing:.02em;white-space:pre-line;
  text-shadow:0 4px 26px rgba(0,0,0,.55)}
.rule{width:126px;height:6px;background:#d9a45b;margin:38px 0 0}
.bullets{margin-top:34px;display:flex;flex-direction:column;gap:20px}
.b{font-size:40px;line-height:1.36;color:#f0ebe2;display:flex;gap:18px;align-items:flex-start}
.b:before{content:"";width:12px;height:12px;background:#d9a45b;margin-top:22px;flex:0 0 12px}
.term{margin-top:30px;background:rgba(0,0,0,.68);border-left:5px solid #d9a45b;
  padding:20px 24px 18px;max-width:100%}
.term-label{font-family:"SF Mono",Menlo,monospace;font-size:22px;letter-spacing:.16em;
  color:#d9a45b;margin-bottom:12px}
.term pre{font-family:"SF Mono",Menlo,monospace;font-size:25px;line-height:1.55;
  color:#e7e1d6;white-space:pre-wrap;word-break:break-all}
.foot{margin-top:auto;padding-top:18px;display:flex;justify-content:space-between;
  font-family:"SF Mono",Menlo,monospace;font-size:22px;color:#7d8792;letter-spacing:.06em}
"""


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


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


def tts_say(text: str, out: Path, voice: str, rate: int = 200) -> None:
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


def make_html(scene: dict, idx: int, total: int, out: Path, assets: Path, repo: str) -> None:
    image = assets / scene["image"]
    if not image.exists():
        raise SystemExit(f"缺少配图：{image}")
    bullets = "".join(f'<div class="b">{html.escape(str(b))}</div>' for b in scene.get("bullets", []))
    term_html = ""
    term = scene.get("terminal")
    if term:
        lines = "\n".join(html.escape(str(x)) for x in term.get("lines", []))
        term_html = (f'<div class="term"><div class="term-label">{html.escape(str(term.get("label", "")))}'
                     f'</div><pre>{lines}</pre></div>')
    title = html.escape(scene["title"]).replace("\n", "<br>")
    top = (f'<div class="top"><span><b>算力调度局</b> · FLEET ROUTER</span>'
           f'<span>{idx:02d} / {total:02d}</span></div>')
    if scene.get("layout") == "cover":
        card = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head>
<body><div class="card">
  <img class="bg" src="{image.as_uri()}" alt="">
  <div class="shade-cover"></div>
  <div class="inner">
    {top}
    <div class="foot"><span>{html.escape(repo)}</span><span>固定封面</span></div>
  </div>
</div></body></html>"""
    else:
        card = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head>
<body><div class="card">
  <img class="bg" src="{image.as_uri()}" alt="">
  <div class="shade"></div>
  <div class="inner">
    {top}
    <div class="kicker">{html.escape(scene.get("kicker", ""))}</div>
    <div class="title serif">{title}</div>
    <div class="rule"></div>
    <div class="bullets">{bullets}</div>
    {term_html}
    <div class="foot"><span>{html.escape(repo)}</span><span>配图 · DSH Images（AI 生成）</span></div>
  </div>
</div></body></html>"""
    out.write_text(card, encoding="utf-8")


def shot(html_path: Path, png: Path, node: str) -> None:
    r = run([node, str(RENDER_MJS), "--html", str(html_path), "--out", str(png.parent),
             "--selector", ".card", "--port", str(CDP_PORT)])
    if r.returncode != 0:
        raise SystemExit(f"截图失败：{(r.stderr or r.stdout)[-400:]}")
    produced = png.parent / ".png"   # render.mjs 用元素 id 命名，我们的卡片没有 id
    if produced.exists():
        produced.replace(png)
    elif not png.exists():
        raise SystemExit(f"截图没产出：{png}")


def make_segment_video(png: Path, dur: float, out: Path, i: int, zoom_in: bool) -> Path:
    seg = out / f"v{i:02d}.mp4"
    frames = max(1, int(round(dur * FPS)))
    if zoom_in:
        z = "min(zoom+0.00020,1.06)"
    else:
        z = "if(eq(on,1),1.06,max(zoom-0.00020,1.0))"
    vf = (f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
          f"d={frames}:s={W}x{H}:fps={FPS}")
    r = run([str(FFMPEG), "-y", "-loop", "1", "-i", str(png), "-vf", vf,
             "-t", f"{dur:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-preset", "medium", "-crf", "21", str(seg)])
    if r.returncode != 0 or not seg.exists():
        raise SystemExit(f"第 {i} 段画面合成失败：{r.stderr[-500:]}")
    return seg


def make_segment_audio(wav: Path, dur: float, out: Path, i: int) -> Path:
    seg = out / f"a{i:02d}.m4a"
    r = run([str(FFMPEG), "-y", "-i", str(wav),
             "-af", "aresample=44100,pan=stereo|c0=c0|c1=c0,apad",
             "-t", f"{dur:.3f}", "-c:a", "aac", "-b:a", "192k", str(seg)])
    if r.returncode != 0 or not seg.exists():
        raise SystemExit(f"第 {i} 段音频合成失败：{r.stderr[-500:]}")
    return seg


def combine(videos: list[Path], audios: list[Path], durs: list[float], out: Path) -> tuple[Path, float]:
    n = len(videos)
    total = sum(durs) - XFADE * (n - 1)
    cmd = [str(FFMPEG), "-y"]
    for v in videos:
        cmd += ["-i", str(v)]
    for a in audios:
        cmd += ["-i", str(a)]
    filters = []
    vlabel = "0:v"
    cur = durs[0]
    for i in range(1, n):
        offset = cur - XFADE
        outlabel = f"v{i}"
        filters.append(f"[{vlabel}][{i}:v]xfade=transition=fade:duration={XFADE}:"
                       f"offset={offset:.3f}[{outlabel}]")
        cur = cur + durs[i] - XFADE
        vlabel = outlabel
    filters.append(f"[{vlabel}]fade=t=in:st=0:d=0.35,"
                   f"fade=t=out:st={max(0, total - 0.6):.3f}:d=0.6[vfinal]")
    alabel = f"{n}:a"
    for i in range(1, n):
        outlabel = f"a{i}"
        filters.append(f"[{alabel}][{n + i}:a]acrossfade=d={XFADE}:c1=tri:c2=tri[{outlabel}]")
        alabel = outlabel
    filters.append(f"[{alabel}]afade=t=in:st=0:d=0.25,"
                   f"afade=t=out:st={max(0, total - 0.5):.3f}:d=0.5[afinal]")
    cmd += ["-filter_complex", ";".join(filters),
            "-map", "[vfinal]", "-map", "[afinal]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart", str(out)]
    r = run(cmd)
    if r.returncode != 0:
        raise SystemExit(f"拼接失败：{r.stderr[-1200:]}")
    return out, total


def main() -> int:
    global FFMPEG, FFPROBE
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", default=_default_script())
    ap.add_argument("--assets", default="")
    ap.add_argument("--out", default=str(ROOT / "build_video"))
    ap.add_argument("--ffmpeg", default="")
    ap.add_argument("--ffprobe", default="", help="ffprobe 路径；默认取 ffmpeg 同级 ffprobe，再回退 PATH")
    ap.add_argument("--browser", default="", help="覆盖自动探测的浏览器路径（等价 FLEET_BROWSER）")
    ap.add_argument("--voice", default="", help="macOS say 中文音色名，默认 Tingting（缺失时自动回退 Meijia/Sinji）")
    ap.add_argument("--audio-dir", default="", help="预生成配音目录：s00.wav、s01.wav…（覆盖 say）")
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

    script_path = Path(a.script)
    data = json.loads(script_path.read_text(encoding="utf-8"))
    scenes = data["scenes"]
    assets = Path(a.assets) if a.assets else (script_path.parent / "assets")
    repo = data.get("repo", "github.com/woofeast/fleet-router")
    voice = a.voice or _pick_voice()
    audio_dir = Path(a.audio_dir) if a.audio_dir else None

    print(f"浏览器：{browser}")
    print(f"node：{node}")
    print(f"ffmpeg：{FFMPEG}")
    print(f"场景数：{len(scenes)} 音色：{voice if not audio_dir else '外部配音 ' + str(audio_dir)}")
    browser_proc = start_browser(out, browser)

    wavs = []
    for i, sc in enumerate(scenes):
        wav = out / f"s{i:02d}.wav"
        if audio_dir:
            src = audio_dir / f"s{i:02d}.wav"
            if not src.exists():
                alt = audio_dir / f"c{i + 1:03d}.wav"
                src = alt if alt.exists() else src
            if not src.exists():
                raise SystemExit(f"缺少配音：{src}")
            shutil.copy2(src, wav)
        else:
            tts_say(sc.get("say_tts") or sc["say"], wav, voice)
        wavs.append(wav)
        print(f"[{i + 1:02d}/{len(scenes)}] {sc.get('kicker', '').strip() or sc['title'][:18]}  "
              f"{probe_dur(wav):.2f}s", flush=True)

    segs_v, segs_a, durs, meta = [], [], [], []
    for i, (sc, wav) in enumerate(zip(scenes, wavs)):
        png = out / f"p{i:02d}.png"
        hp = out / f"p{i:02d}.html"
        make_html(sc, i + 1, len(scenes), hp, assets, repo)
        shot(hp, png, node)
        dur = probe_dur(wav) + END_PAD
        segs_v.append(make_segment_video(png, dur, out, i, zoom_in=(i % 2 == 0)))
        segs_a.append(make_segment_audio(wav, dur, out, i))
        durs.append(dur)
        meta.append({"i": i, "kicker": sc.get("kicker", ""), "title": sc["title"],
                     "image": sc["image"], "dur": round(dur, 2),
                     "say_len": len(sc["say"])})

    final = out / "算力调度局-口播.mp4"
    final, total = combine(segs_v, segs_a, durs, final)
    # 用实际时长补 meta（start 约等于扣除 crossfade 的累计）
    start = 0.0
    for i, m in enumerate(meta):
        m["start"] = round(start, 2)
        start += durs[i] - (XFADE if i < len(meta) - 1 else 0)
    meta_all = {"title": data.get("title", "算力调度局 · fleet-router"),
                "repo": repo, "total": round(total, 2), "fps": FPS,
                "size": f"{W}x{H}",
                "voice": data.get("voice") or ("external" if audio_dir else voice),
                "images": data.get("images", ""),
                "cover": data.get("cover", ""),
                "tests": data.get("tests", ""),
                "scenes": meta}
    (out / "meta.json").write_text(json.dumps(meta_all, ensure_ascii=False, indent=2), encoding="utf-8")
    for p in segs_v + segs_a:
        p.unlink(missing_ok=True)
    browser_proc.terminate()
    print(f"\n成片：{final}  {total:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
