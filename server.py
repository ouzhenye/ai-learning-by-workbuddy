#!/usr/bin/env python3
"""本地同步服务：接收学习页面【提交】的学习记录，落盘到 data/inbox/ 并触发 sync.py。

仅监听 127.0.0.1，不对外暴露；不接收、不存储任何凭据。
启动（在项目目录下）：
    python3 server.py                 # 默认端口 8765
    WB_SYNC_PORT=9000 python3 server.py
    GITHUB_TOKEN=github_pat_xxx python3 server.py   # 让本次服务进程具备推送能力（env 不落盘）

由 WorkBuddy 生成。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INBOX = ROOT / "data" / "inbox"
SYNC = ROOT / "sync.py"
MAX_BODY = 1024 * 1024
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Handler(BaseHTTPRequestHandler):
    server_version = "WorkBuddySync/1.0"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("[sync-server] " + fmt % args, flush=True)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            self._send(200, {"ok": True, "service": "workbuddy-ai-learning-sync",
                             "push_credential": bool(os.environ.get("GITHUB_TOKEN", "").strip())})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path.rstrip("/") != "/api/submit":
            self._send(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not length or length > MAX_BODY:
            self._send(413, {"ok": False, "error": "请求体为空或超过 1MB"})
            return
        try:
            rec = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send(400, {"ok": False, "error": "JSON 解析失败"})
            return
        date = str(rec.get("date", "")).strip()
        if not DATE_RE.match(date):
            self._send(400, {"ok": False, "error": "date 字段须为 YYYY-MM-DD"})
            return
        if not isinstance(rec.get("details"), list) or not isinstance(rec.get("answered"), int):
            self._send(400, {"ok": False, "error": "缺少有效的 answered / details 字段"})
            return

        INBOX.mkdir(parents=True, exist_ok=True)
        target = INBOX / f"study-record-{date}.json"
        target.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[sync-server] 已写入 {target.name}，触发 sync.py", flush=True)

        try:
            p = subprocess.run(
                [sys.executable, str(SYNC), "--message",
                 f"sync: 页面提交触发学习记录同步（{date}）（来自 WorkBuddy）"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=180,
            )
            out = (p.stdout or "") + (p.stderr or "")
        except subprocess.TimeoutExpired:
            p = None
            out = "sync.py 执行超时（180 秒）"
        code = p.returncode if p else 124
        self._send(200, {"ok": True, "file": target.name, "sync_code": code,
                         "sync_ok": code == 0, "output": out.strip()})


def main():
    ap = argparse.ArgumentParser(description="本地同步服务（来自 WorkBuddy）")
    ap.add_argument("--port", type=int, default=int(os.environ.get("WB_SYNC_PORT", "8765")))
    args = ap.parse_args()
    if not SYNC.exists():
        print(f"找不到 {SYNC}", file=sys.stderr)
        return 1
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"本地同步服务已启动: http://127.0.0.1:{args.port}（仅本机）")
    print(f"推送凭据: {'已通过环境变量提供（不落盘）' if os.environ.get('GITHUB_TOKEN','').strip() else '未配置，sync.py 将尝试本机 git 凭据'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
