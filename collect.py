"""6개 학교 경쟁률을 모아 화면용 데이터(dict)로 만든다. server.py 와 build.py 가 함께 쓴다."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import scraper

SOURCES = [
    "Sl5KQ2hOVkolJjlKN2ZUZg==",
    "Sl5KQyVgOFZKJSY5SjdmVGY=",
    "Sl5KQ2hifEolJjlKN2ZUZg==",
    "Sl5KfGhWTUolJjlKN2ZUZg==",
    "Sl5KQ2gmSiUmOUo3ZlRm",
    "Sl5KfGhyNjh8TmBKJSY5SjdmVGY=",
]
MAX_SNAPSHOTS = 400  # 학교당
KST = timezone(timedelta(hours=9))


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def _snapshot(d):
    snap = {"as_of": d["as_of"], "tracks": {}}
    for t in d["tracks"]:
        snap["tracks"][t["caption"]] = {
            "total": (t["total"] or {}).get("apply"),
            "units": {u["label"]: u["apply"] for u in t["units"]},
        }
    if d["summary"] and d["summary"]["total"]:
        snap["total"] = d["summary"]["total"]["apply"]
    return snap


def _fetch_one(code):
    d = scraper.parse(scraper.fetch(code))
    d["code"] = code
    d["url"] = scraper.BASE + code
    return d


def collect(history, previous_schools=()):
    """history(dict) 를 갱신하고 화면용 데이터를 돌려준다.

    가져오기에 실패한 학교는 previous_schools 의 값을 stale 로 표시해 유지한다.
    """
    prev_by_code = {s.get("code"): s for s in previous_schools}
    results, errors = [], []
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as ex:
        futs = {code: ex.submit(_fetch_one, code) for code in SOURCES}
        for code in SOURCES:
            try:
                d = futs[code].result()
                if not d.get("summary"):
                    raise ValueError("경쟁률 표를 찾지 못함")
                results.append(d)
            except Exception as e:  # 한 곳이 실패해도 나머지는 보여 준다
                errors.append({"code": code, "error": f"{type(e).__name__}: {e}"})
                if code in prev_by_code:
                    results.append(dict(prev_by_code[code], stale=True))

    for d in results:
        if d.get("stale"):
            continue
        h = history.setdefault(d["code"], [])
        snap = _snapshot(d)
        if not h or h[-1]["as_of"] != snap["as_of"]:
            h.append(snap)
            del h[:-MAX_SNAPSHOTS]
        prev = h[-2] if len(h) >= 2 else None
        d["prev_as_of"] = prev["as_of"] if prev else None
        for t in d["tracks"]:
            pt = prev["tracks"].get(t["caption"]) if prev else None
            for u in t["units"]:
                pv = pt["units"].get(u["label"]) if pt else None
                u["delta"] = (u["apply"] - pv) if (pv is not None and u["apply"] is not None) else None
        d["trend"] = [{"as_of": s["as_of"], "total": s.get("total")} for s in h]

    order = {c: i for i, c in enumerate(SOURCES)}
    results.sort(key=lambda d: order.get(d.get("code"), 99))
    return {
        "schools": results,
        "errors": errors,
        "fetched_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"),
    }
