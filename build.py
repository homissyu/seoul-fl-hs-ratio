"""한 번 수집해서 docs/data.json 과 history.json 을 쓴다. GitHub Actions 가 5분마다 실행한다.

python3 build.py
"""
import os
import sys

import collect

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "docs", "data.json")
HISTORY = os.path.join(HERE, "history.json")

history = collect.load_json(HISTORY, {})
previous = collect.load_json(DATA, {}).get("schools", [])
state = collect.collect(history, previous)
collect.save_json(HISTORY, history)
collect.save_json(DATA, state)

ok = len([s for s in state["schools"] if not s.get("stale")])
print(f"[{state['fetched_at']}] 성공 {ok}, 실패 {len(state['errors'])}")
for e in state["errors"]:
    print("  실패:", e["code"], e["error"], file=sys.stderr)
# 전부 실패해도 이전 데이터를 유지했으므로 워크플로는 실패로 끝내지 않는다
