#!/usr/bin/env python3
"""从 data/state.json 幂等渲染单文件学习页面 index.html，并同步每日归档快照。"""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATE = DATA / "state.json"
TEMPLATE = ROOT / "template.html"
OUTPUT = ROOT / "index.html"
DAILY = DATA / "daily"


def load_state():
    with STATE.open(encoding="utf-8") as f:
        return json.load(f)


def validate(s):
    errors = []
    topic_ids = {t["id"] for t in s["topics"]}
    for t in s["topics"]:
        for p in t["prereq"]:
            if p not in topic_ids:
                errors.append(f"主题 {t['id']} 的先修依赖 {p} 不存在")
            if p == t["id"]:
                errors.append(f"主题 {t['id']} 存在自环依赖")
    # 依赖环检测（DFS）
    graph = {t["id"]: t["prereq"] for t in s["topics"]}
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {k: WHITE for k in graph}

    def dfs(n, path):
        color[n] = GRAY
        for m in graph.get(n, []):
            if color.get(m) == GRAY:
                errors.append("依赖环: " + " -> ".join(path + [n, m]))
            elif color.get(m) == WHITE:
                dfs(m, path + [n])
        color[n] = BLACK

    for n in graph:
        if color[n] == WHITE:
            dfs(n, [])

    # 稳定 ID 与签名唯一性
    seen = {}
    for d in s["daily"]:
        for item_type in ("knowledge", "quiz"):
            for it in d[item_type]:
                key = it["id"]
                if key in seen:
                    errors.append(f"稳定 ID 重复: {key}（{seen[key]} 与 {d['date']}）")
                seen[key] = d["date"]
                if it["topic_id"] not in topic_ids:
                    errors.append(f"{key} 引用了不存在的主题 {it['topic_id']}")
                if "sig" not in it:
                    errors.append(f"{key} 缺少语义签名 sig")
    # 推送清单与每日内容一致性
    for p in s["pushLog"]:
        if p["knowledge_count"] != len(p["knowledge_ids"]):
            errors.append(f"{p['date']} 推送清单知识点计数不一致")
        if p["quiz_count"] != len(p["quiz_ids"]):
            errors.append(f"{p['date']} 推送清单题目计数不一致")
    return errors


def render(s):
    tpl = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(s, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    html = tpl.replace("__APP_DATA__", payload).replace("__BUILD_TIME__", stamp)
    OUTPUT.write_text(html, encoding="utf-8")
    DAILY.mkdir(parents=True, exist_ok=True)
    for d in s["daily"]:
        (DAILY / f"{d['date']}.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return len(html)


def main():
    s = load_state()
    errs = validate(s)
    if errs:
        print("数据校验未通过：", file=sys.stderr)
        for e in errs:
            print("  - " + e, file=sys.stderr)
        return 1
    size = render(s)
    k = sum(len(d["knowledge"]) for d in s["daily"])
    q = sum(len(d["quiz"]) for d in s["daily"])
    print(f"渲染完成: {OUTPUT}")
    print(f"阶段 {len(s['stages'])} · 主题 {len(s['topics'])} · 每日归档 {len(s['daily'])} 天 · 知识点 {k} · 选择题 {q}")
    print(f"已推送清单 {len(s['pushLog'])} 次 · 学习记录 {len(s['studyRecord'])} 条 · 变更日志 {len(s['changeLog'])} 条")
    print(f"页面大小 {size:,} 字节 · 无外部依赖")
    return 0


if __name__ == "__main__":
    sys.exit(main())
