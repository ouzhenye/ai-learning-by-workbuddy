#!/usr/bin/env python3
"""一键同步：合并 data/inbox 学习记录 → 校验并渲染页面 → git commit → git push。

用法:
  python3 sync.py              # 合并 inbox、渲染、提交并推送
  python3 sync.py --dry-run    # 只演示：解析 inbox 并打印将要合并的内容，不写盘不提交
  python3 sync.py --no-push    # 合并、渲染、提交，但不推送
  python3 sync.py --message "自定义提交信息"

推送凭据（任选其一，均不落盘到本脚本）:
  1) 已配置 git 凭据（macOS 钥匙串 / SSH key）
  2) 临时环境变量：GITHUB_TOKEN=<fine-grained PAT> python3 sync.py
     （仅本次进程内以 http.extraheader 传入，不写入 remote 与磁盘）

由 WorkBuddy 生成。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATE = DATA / "state.json"
INBOX = DATA / "inbox"
ARCHIVE = INBOX / "archive"

sys.path.insert(0, str(ROOT))
import build  # noqa: E402  复用 validate / render


def save_state(state):
    """仅在内容发生变化时写盘，避免产生无意义的提交。"""
    new = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    try:
        old = STATE.read_text(encoding="utf-8")
        if json.loads(old) == state and old.strip() == new.strip():
            return False
    except (OSError, ValueError):
        pass
    STATE.write_text(new, encoding="utf-8")
    return True


def inbox_files():
    if not INBOX.exists():
        return []
    return sorted(
        p for p in INBOX.glob("*.json")
        if p.is_file() and not p.name.startswith(".")
    )


def to_record(payload, state, src_name):
    """把页面导出的 study-record JSON 规整为 studyRecord 条目。"""
    date = str(payload.get("date", "")).strip()
    if not date:
        raise ValueError("缺少 date 字段")
    details = payload.get("details") or []
    answered = int(payload.get("answered", len(details)) or 0)
    correct = int(payload.get("correct", sum(1 for d in details if d.get("correct"))) or 0)
    accuracy = payload.get("accuracy")
    if accuracy is None:
        accuracy = round(correct / answered, 3) if answered else 0.0
    partial = bool(payload.get("partial", False))
    # 当日知识点数量作为「已学知识点」参考值
    day = next((d for d in state["daily"] if d.get("date") == date), None)
    studied = len(day.get("knowledge", [])) if day else None
    note = "页面提交" + ("（部分作答）" if partial else "")
    if not day:
        note += "；该日期无每日推送记录"
    rec = {
        "date": date,
        "submitted_at": payload.get("submitted_at", ""),
        "quiz_total": int(payload.get("quiz_total", len(details)) or 0),
        "answered": answered,
        "correct": correct,
        "accuracy": accuracy,
        "partial": partial,
        "studied": studied,
        "note": note,
        "details": details,
        "source_file": src_name,
    }
    return rec


def merge_inbox(state, dry_run=False):
    """按 date 合并学习记录；返回 (变更摘要列表, 待归档文件列表)。"""
    changes, done = [], []
    for f in inbox_files():
        try:
            payload = json.loads(f.read_text(encoding="utf-8"))
            rec = to_record(payload, state, f.name)
        except Exception as e:  # 单个坏文件不影响其它文件
            print(f"  跳过无法解析的文件 {f.name}: {e}", file=sys.stderr)
            continue
        old = next((r for r in state["studyRecord"] if r.get("date") == rec["date"]), None)
        if old and str(old.get("submitted_at", "")) > str(rec.get("submitted_at", "")):
            print(f"  跳过较旧的提交 {f.name}（已有更新的 {rec['date']} 记录）")
            done.append(f)
            continue
        if old:
            state["studyRecord"].remove(old)
        state["studyRecord"].append(rec)
        changes.append(rec)
        done.append(f)
        print(f"  合并 {f.name} → {rec['date']}：已答 {rec['answered']} · 正确 {rec['correct']} · 正确率 {rec['accuracy']*100:.0f}%")
    state["studyRecord"].sort(key=lambda r: str(r.get("date", "")))
    return changes, done


def archive(files, dry_run=False):
    if not files or dry_run:
        return
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for f in files:
        shutil.move(str(f), str(ARCHIVE / f"{stamp}__{f.name}"))


def index_needs_render(state):
    """页面内嵌数据是否与 state.json 一致；构建时间戳变化不算内容变化。"""
    import re
    try:
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        m = re.search(
            r'<script id="APP_DATA" type="application/json">(.*?)</script>', html, re.S
        )
        return m is None or json.loads(m.group(1)) != state
    except (OSError, ValueError):
        return True


def git(*args, check=False, capture=False):
    p = subprocess.run(
        ["git", *args], cwd=str(ROOT), text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if check and p.returncode != 0:
        msg = (p.stderr or p.stdout or "").strip()
        raise RuntimeError(msg or f"git {' '.join(args)} 失败")
    return p


def git_commit(message):
    if git("rev-parse", "--is-inside-work-tree", capture=True, check=True).stdout.strip() != "true":
        return None
    git("add", "-A")
    staged = git("diff", "--cached", "--quiet")
    if staged.returncode == 0:
        return None  # 无变更
    git("commit", "-m", message)
    sha = git("rev-parse", "--short", "HEAD", capture=True).stdout.strip()
    return sha


def git_push():
    branch = git("rev-parse", "--abbrev-ref", "HEAD", capture=True).stdout.strip() or "main"
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        import base64
        auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        p = git("-c", f"http.extraheader=Authorization: Basic {auth}", "push", "origin", branch, capture=True)
    else:
        p = git("push", "origin", branch, capture=True)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "").strip())
    return branch


def main():
    ap = argparse.ArgumentParser(description="一键同步学习台到 GitHub（来自 WorkBuddy）")
    ap.add_argument("--dry-run", action="store_true", help="只演示，不写盘、不提交、不推送")
    ap.add_argument("--no-push", action="store_true", help="提交但不推送")
    ap.add_argument("--message", default="", help="自定义 commit 信息")
    args = ap.parse_args()

    if not STATE.exists():
        print(f"找不到 {STATE}", file=sys.stderr)
        return 1
    state = json.loads(STATE.read_text(encoding="utf-8"))

    print("1) 合并 data/inbox/ 学习记录")
    changes, done = merge_inbox(state, dry_run=args.dry_run)
    if not changes:
        print("   无新记录可合并")

    errs = build.validate(state)
    if errs:
        print("数据校验未通过：", file=sys.stderr)
        for e in errs:
            print("  - " + e, file=sys.stderr)
        return 1

    if args.dry_run:
        print("2) [dry-run] 跳过写盘、渲染、提交与推送")
        return 0

    print("2) 检查 state.json 与 index.html")
    changed = save_state(state)
    need_render = changed or index_needs_render(state)
    if need_render:
        size = build.render(state)
        print(f"   已写入 state.json 并渲染 index.html {size:,} 字符")
    else:
        print("   内容未变化，跳过写盘与渲染")
    archive(done)

    msg = args.message or f"sync: 合并学习记录并更新学习台（{datetime.now():%Y-%m-%d %H:%M}）（来自 WorkBuddy）"
    print("3) git 提交")
    sha = git_commit(msg)
    print(f"   {('提交 ' + sha) if sha else '无变更，无需提交'}")

    if args.no_push:
        print("4) [--no-push] 跳过推送")
        return 0

    print("4) 推送到 GitHub")
    try:
        branch = git_push()
        print(f"   已推送 {branch} → origin")
    except Exception as e:
        print("   推送失败，改动已在本地提交，稍后可再次执行 push：", file=sys.stderr)
        print("   " + str(e).splitlines()[0], file=sys.stderr)
        print("   提示：配置 SSH key 或 git 凭据；或临时 GITHUB_TOKEN=... python3 sync.py", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
