"""서울지역 외고 경쟁률 대시보드 — 로컬 실행용.

python3 server.py  →  http://localhost:8765

5분마다 수집해 docs/data.json 과 history.json 을 갱신하고 docs/ 를 서빙한다.
GitHub Pages 에서는 build.py 를 Actions 가 대신 실행한다.
"""
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import collect

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")
DATA = os.path.join(DOCS, "data.json")
HISTORY = os.path.join(HERE, "history.json")
PORT = int(os.environ.get("PORT", "8765"))
INTERVAL = 300  # 초


def refresh():
    history = collect.load_json(HISTORY, {})
    previous = collect.load_json(DATA, {}).get("schools", [])
    state = collect.collect(history, previous)
    collect.save_json(HISTORY, history)
    collect.save_json(DATA, state)
    ok = len([s for s in state["schools"] if not s.get("stale")])
    print(f"[{state['fetched_at']}] 갱신: 성공 {ok}, 실패 {len(state['errors'])}", flush=True)


def loop():
    while True:
        try:
            refresh()
        except Exception as e:
            print("갱신 실패:", e, file=sys.stderr, flush=True)
        time.sleep(INTERVAL)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=DOCS, **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        if self.path.startswith("/data.json"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    threading.Thread(target=loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"http://localhost:{PORT} 에서 대시보드를 엽니다 (5분마다 갱신)", flush=True)
    srv.serve_forever()
