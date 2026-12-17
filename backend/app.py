# -*- coding: utf-8 -*-
"""三国杀 1v1 数值实验室 HTTP 服务。

标准库 ThreadingHTTPServer，只监听 127.0.0.1；静态前端 + JSON API。
接口定义见 HANDOFF.md §4 / §8.6。
"""
import json
import os
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

try:
    from .paths import BASE as BASE_DIR  # 包内导入（PyInstaller / import backend.app）
except ImportError:  # 直接 python backend/app.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from backend.paths import BASE as BASE_DIR
sys.path.insert(0, str(BASE_DIR))

from backend.game_session import GameSession
from backend.stats import build_stats

try:
    from backend.rules_patch import HERO_POOL
except Exception:  # 防御：核心模块仍在写时也不至于整个服务起不来
    HERO_POOL = ["zhangliao", "lvbu", "guanyu", "zhouyu",
                 "zhangfei", "sunquan", "zhugeliang"]

FRONTEND = BASE_DIR / "frontend"
PORT = int(os.environ.get("PORT", "8000"))
MAX_SESSIONS = 32

SESSIONS = {}
_LOCK = threading.Lock()

HERO_IDS = list(HERO_POOL) if isinstance(HERO_POOL, (list, tuple, set)) else list(HERO_POOL.keys())
HERO_DISPLAY = {"guanyu": "界关羽（本地技能组）"}

MIME = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".png": "image/png", ".svg": "image/svg+xml", ".gif": "image/gif", ".ico": "image/x-icon",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, rel):
        root = FRONTEND.resolve()
        p = (FRONTEND / rel).resolve()
        if not str(p).startswith(str(root)):
            self._json({"ok": False, "error": "forbidden"}, 403)
            return
        if not p.is_file():
            self._json({"ok": False, "error": "not found"}, 404)
            return
        body = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(p.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _heroes(self):
        st = build_stats()
        wr1 = {r["id"]: r["winrate"] for r in st.get("ranking_1v1", [])}
        wr2 = {r["id"]: r["winrate"] for r in st.get("ranking_2v2", [])}
        hp = {r["id"]: r.get("hp") for r in st.get("ranking_1v1", [])}
        names = {r["id"]: r["name"] for r in st.get("ranking_1v1", [])}
        out = []
        for hid in HERO_IDS:
            out.append({
                "id": hid,
                "name": HERO_DISPLAY.get(hid, names.get(hid, hid)),
                "max_hp": hp.get(hid),
                "winrate_1v1": wr1.get(hid),
                "winrate_2v2": wr2.get(hid),
            })
        return out

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        try:
            if path == "/api/stats":
                self._json(build_stats())
                return
            if path == "/api/heroes":
                self._json({"heroes": self._heroes()})
                return
            if path == "/api/state":
                gid = parse_qs(u.query).get("game_id", [None])[0]
                s = SESSIONS.get(gid) if gid else None
                if not s:
                    self._json({"ok": False, "error": "no such game"}, 404)
                    return
                self._json({"state": s.snapshot()})
                return
            # 其余一律当静态文件（index.html / style.css / app.js / static/* ...）
            self._static(path.lstrip("/") or "index.html")
        except Exception as ex:
            traceback.print_exc()
            self._json({"ok": False, "error": repr(ex)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        path = u.path
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception as ex:
            self._json({"ok": False, "error": "bad json: " + repr(ex)}, 400)
            return
        try:
            if path == "/api/new":
                hid, eid = body.get("hero_id"), body.get("enemy_id")
                if hid not in HERO_IDS or eid not in HERO_IDS or hid == eid:
                    self._json({"ok": False, "error": "invalid hero selection"}, 400)
                    return
                seed = body.get("seed")
                seed = int(seed) if seed not in (None, "") else None
                s = GameSession(hid, eid, seed=seed)
                # HTTP 模式：AI 分步结算，每条关键动作 sleep 2~5 秒随机，让对手决策逐步呈现。
                # 测试脚本直连 GameSession 不设此项（默认 0），不受影响。
                s.pace_ai_min = float(os.environ.get("PACE_AI_MIN", "2.0"))
                s.pace_ai_max = float(os.environ.get("PACE_AI_MAX", "5.0"))
                with _LOCK:
                    if len(SESSIONS) >= MAX_SESSIONS:
                        for k in list(SESSIONS)[:8]:
                            SESSIONS.pop(k, None)
                    SESSIONS[s.id] = s
                s.start()
                self._json({"game_id": s.id, "state": s.snapshot()})
                return

            if path == "/api/action":
                gid = body.get("game_id")
                s = SESSIONS.get(gid) if gid else None
                if not s:
                    self._json({"ok": False, "error": "no such game"}, 404)
                    return
                ok, err, snap = s.submit(body.get("action") or {})
                self._json({"ok": ok, "error": err, "state": snap if snap is not None else s.snapshot()})
                return

            if path == "/api/reset":
                with _LOCK:
                    SESSIONS.clear()
                self._json({"ok": True})
                return

            self._json({"ok": False, "error": "unknown endpoint"}, 404)
        except Exception as ex:
            traceback.print_exc()
            self._json({"ok": False, "error": repr(ex)}, 500)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    srv.daemon_threads = True
    print(f"http://127.0.0.1:{PORT}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
