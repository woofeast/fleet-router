#!/usr/bin/env python3
"""fleet-router · 多机共享记忆客户端（零依赖，连 dsh-mneme-serve 中枢）

任一台机器都可用它读写「唯一权威」的共享记忆中枢，避免每台机器各存一份
对不上的记忆。

    python3 mem_hub.py status                     # 中枢健康/版本/记忆数
    python3 mem_hub.py search "<关键词>"          # 跨机搜索
    python3 mem_hub.py add <type> <title> <内容>   # 写一条（type: project/decision/...）
    python3 mem_hub.py list                       # 最近记忆
    python3 mem_hub.py get <id>                   # 读单条
    python3 mem_hub.py doc <绝对路径> <标题> <摘要> # 登记文档指针（正文留在磁盘）

配置（任选其一，环境变量优先）：
    export FLEET_MEM_HUB=http://<中枢tailnet地址>:8792
    export FLEET_MEM_TOKEN=<bearer token>
    或把 token 写进 --token-file 指定的文件（默认 ./fleet-mem.token，权限 600）

协议（与 dsh-mneme-serve 0.18.x 对齐，实测）：
    GET  /health                    无需 token，返回版本与能力
    GET  /status                    需 token，返回记忆总数/类型分布
    GET  /memories?limit=N          需 token，返回最近记忆
    GET  /memories/<id>             需 token，返回单条
    POST /memories                  需 token，写入 {type,title,content,importance,tags}
    GET  /search?q=...&limit=N      需 token，跨机搜索
无 token 的受保护端点一律 401。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

HUB = os.environ.get("FLEET_MEM_HUB", "")
TOKEN = os.environ.get("FLEET_MEM_TOKEN", "")
VALID_TYPES = ("preference", "project", "decision", "history",
               "rejected_solution", "pitfall", "constraint", "summary")


def _token(token_file: str) -> str:
    if TOKEN:
        return TOKEN
    if token_file and os.path.exists(token_file):
        with open(token_file, encoding="utf-8") as f:
            return f.read().strip()
    return ""


def _call(hub: str, path: str, data=None, token: str = "") -> dict:
    if not hub:
        raise SystemExit("未配置中枢地址：export FLEET_MEM_HUB=http://<中枢>:8792")
    req = urllib.request.Request(
        hub.rstrip("/") + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json"} if token else {},
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:200]
        if e.code == 401:
            raise SystemExit("401 未授权：请 export FLEET_MEM_TOKEN=... 或 --token-file 指定 token 文件")
        raise SystemExit(f"HTTP {e.code}: {body}")
    except urllib.error.URLError as e:
        raise SystemExit(f"连不上中枢 {hub}：{e.reason}")


def main() -> int:
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("cmd")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--hub", default=HUB, help="中枢地址（等价 FLEET_MEM_HUB）")
    ap.add_argument("--token-file", default="fleet-mem.token",
                    help="token 文件路径（默认 ./fleet-mem.token，权限应为 600）")
    a = ap.parse_args()
    token = _token(a.token_file)
    hub = a.hub or HUB

    cmd = a.cmd
    if cmd == "status":
        d = _call(hub, "/status", token=token)
        m = d.get("memories", {})
        print(f"hub: {hub}")
        print(f"version {d.get('version')}  memories {m.get('total', 0)}  entities {d.get('entities', 0)}")
        by = m.get("byType") or {}
        if by:
            print("byType: " + "  ".join(f"{k}={v}" for k, v in sorted(by.items()) if v))
        return 0

    if cmd == "search":
        q = a.args[0] if a.args else ""
        d = _call(hub, "/search?limit=10&q=" + urllib.parse.quote(q), token=token)
        items = d.get("items", [])
        for it in items:
            print(f"- [{it.get('type')}] {it.get('title')}")
            print("  " + (it.get("content") or "")[:200].replace("\n", " "))
        if not items:
            print("(no match)")
        return 0

    if cmd == "list":
        n = int(a.args[0]) if a.args and a.args[0].isdigit() else 10
        d = _call(hub, f"/memories?limit={n}", token=token)
        for it in d.get("items", []):
            print(f"- [{it.get('type')}] {it.get('title')}  ({it.get('id', '')[:8]})")
        return 0

    if cmd == "get":
        if not a.args:
            raise SystemExit("usage: mem_hub.py get <id>")
        d = _call(hub, "/memories/" + urllib.parse.quote(a.args[0]), token=token)
        print(f"[{d.get('type')}] {d.get('title')}")
        print(d.get("content") or "")
        print(f"--- id={d.get('id')} tags={d.get('tags')} importance={d.get('importance')}")
        return 0

    if cmd == "add":
        if len(a.args) < 3:
            raise SystemExit("usage: mem_hub.py add <type> <title> <content...>")
        typ, title = a.args[0], a.args[1]
        content = " ".join(a.args[2:])
        if typ not in VALID_TYPES:
            raise SystemExit(f"type 必须是 {'/'.join(VALID_TYPES)} 之一")
        d = _call(hub, "/memories",
                  {"type": typ, "title": title, "content": content, "importance": 4},
                  token=token)
        print(f"saved: {d.get('id')}  [{typ}] {title}")
        return 0

    if cmd == "doc":
        if len(a.args) < 3:
            raise SystemExit("usage: mem_hub.py doc <绝对路径> <标题> <摘要...>")
        path, title = a.args[0], a.args[1]
        summary = " ".join(a.args[2:])
        # 中枢的 type=document 会被拒，按实测用 project 指针行登记：正文留磁盘，库只存路径+摘要。
        d = _call(hub, "/memories",
                  {"type": "project", "title": title,
                   "content": "path: " + path + "\n" + summary,
                   "importance": 4, "tags": ["kb", "document"]},
                  token=token)
        print(f"registered document pointer: {d.get('id')}  {title}")
        return 0

    if cmd == "health":
        d = _call(hub, "/health", token=token)
        print(f"ok={d.get('ok')}  version={d.get('version')}")
        print("capabilities: " + ", ".join(d.get("capabilities", [])))
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
