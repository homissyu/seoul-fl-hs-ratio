"""uwayapply 경쟁률 페이지를 내려받아 구조화된 데이터로 바꾼다."""
import re
import urllib.request
from html.parser import HTMLParser

BASE = "https://ratio.uwayapply.com/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"


class _Cell:
    __slots__ = ("text", "rowspan", "colspan", "span_id", "is_th", "uid")

    def __init__(self, rowspan, colspan, is_th, uid):
        self.text = ""
        self.rowspan = rowspan
        self.colspan = colspan
        self.span_id = None
        self.is_th = is_th
        self.uid = uid


class _TableParser(HTMLParser):
    """각 <table> 을 (caption, rows[cells]) 로 모은다. 표 안에 표는 없다고 가정."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.cur = None
        self.row = None
        self.cell = None
        self.in_caption = False
        self.uid = 0
        self.meta_texts = []
        self._title = False
        self.title = ""
        self.img_alt = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._title = True
        elif tag == "img" and a.get("id", "").lower() == "uivimg":
            self.img_alt = a.get("alt")
        elif tag == "table":
            self.cur = {"caption": "", "rows": []}
            self.tables.append(self.cur)
        elif self.cur is None:
            return
        elif tag == "caption":
            self.in_caption = True
        elif tag == "tr":
            self.row = []
            self.cur["rows"].append(self.row)
        elif tag in ("td", "th") and self.row is not None:
            self.uid += 1
            def n(k):
                try:
                    return max(1, int(a.get(k) or 1))
                except ValueError:
                    return 1
            self.cell = _Cell(n("rowspan"), n("colspan"), tag == "th", self.uid)
            self.row.append(self.cell)
        elif tag == "span" and self.cell is not None and a.get("id"):
            self.cell.span_id = a["id"]

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        elif tag == "table":
            self.cur = None
            self.row = None
        elif tag == "caption":
            self.in_caption = False
        elif tag in ("td", "th"):
            self.cell = None
        elif tag == "tr":
            self.row = None

    def handle_data(self, data):
        if self._title:
            self.title += data
        if self.cur is None:
            self.meta_texts.append(data)
            return
        if self.in_caption:
            self.cur["caption"] += data
        elif self.cell is not None:
            self.cell.text += data


def _grid(rows):
    """rowspan/colspan 을 펼쳐 2차원 격자로 만든다. 각 칸은 원래 셀 객체."""
    grid = []
    pending = {}  # col -> (cell, remaining)
    for r in rows:
        out = []
        it = iter(r)
        col = 0
        while True:
            if col in pending:
                c, rem = pending[col]
                out.append(c)
                if rem <= 1:
                    del pending[col]
                else:
                    pending[col] = (c, rem - 1)
                col += 1
                continue
            c = next(it, None)
            if c is None:
                # 남은 pending 열 채우기
                while col in pending:
                    c2, rem = pending[col]
                    out.append(c2)
                    if rem <= 1:
                        del pending[col]
                    else:
                        pending[col] = (c2, rem - 1)
                    col += 1
                break
            for _ in range(c.colspan):
                out.append(c)
                if c.rowspan > 1:
                    pending[col] = (c, c.rowspan - 1)
                col += 1
        grid.append(out)
    return grid


def _clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def _num(s):
    m = re.search(r"-?\d[\d,]*", s or "")
    return int(m.group().replace(",", "")) if m else None


def _ratio(s):
    m = re.search(r"(\d+(?:\.\d+)?)\s*:\s*1", s or "")
    return float(m.group(1)) if m else None


def _role(span_id):
    if not span_id:
        return None
    last = span_id.rsplit("_", 1)[-1].upper()
    for key in ("INWON", "APPLY", "RATIO", "UNITNM", "TYPENM", "CAMNM"):
        if last == key:
            return key
    if last.startswith("ETC"):
        return "ETC"
    return None


def _parse_table(tbl):
    rows = tbl["rows"]
    grid = _grid(rows)
    header = None
    header_idx = None
    for i, g in enumerate(grid):
        roles = [_role(c.span_id) if c.is_th else None for c in g]
        if "INWON" in roles and "APPLY" in roles:
            header, header_idx = roles, i
            break
    if header is None:
        return None
    col = {k: header.index(k) for k in ("INWON", "APPLY", "RATIO") if k in header}
    label_cols = [i for i, r in enumerate(header) if r in ("UNITNM", "TYPENM", "CAMNM", "ETC")]
    body = []
    total = None
    for g in grid[header_idx + 1:]:
        if len(g) <= max(col.values()):
            continue
        if all(c.is_th for c in g):
            # 소계/총계 줄
            texts = [_clean(c.text) for c in g]
            total = {
                "label": texts[0],
                "inwon": _num(texts[col["INWON"]]),
                "apply": _num(texts[col["APPLY"]]),
                "ratio": _ratio(texts[col["RATIO"]]) if "RATIO" in col else None,
            }
            continue
        body.append(g)

    # 같은 모집인원 셀을 공유하는 행끼리 묶는다 (통합모집 등)
    groups = []
    for g in body:
        inwon_cell = g[col["INWON"]]
        if groups and groups[-1]["inwon_uid"] == inwon_cell.uid:
            groups[-1]["rows"].append(g)
        else:
            groups.append({"inwon_uid": inwon_cell.uid, "rows": [g]})

    units = []
    for grp in groups:
        rs = grp["rows"]
        first = rs[0]
        # 그룹 전체에 걸친 라벨(같은 셀)을 대표 라벨로
        shared = []
        for ci in label_cols:
            if all(r[ci].uid == first[ci].uid for r in rs):
                t = _clean(first[ci].text)
                if t and t not in shared:
                    shared.append(t)
        if not shared:
            names = []
            for r in rs:
                t = _clean(r[label_cols[0]].text) if label_cols else ""
                if t and t not in names:
                    names.append(t)
            label = "·".join(names) if len(names) <= 6 else f"{names[0]} 외 {len(names)-1}"
            if len(rs) > 1:
                label += " (통합)"
        else:
            label = " ".join(shared)
        # 지원인원: 행마다 고유 셀이면 합, 공유 셀이면 한 번
        seen, apply = set(), 0
        has_apply = False
        for r in rs:
            c = r[col["APPLY"]]
            if c.uid in seen:
                continue
            seen.add(c.uid)
            v = _num(c.text)
            if v is not None:
                apply += v
                has_apply = True
        inwon = _num(first[col["INWON"]].text)
        ratio = _ratio(first[col["RATIO"]].text) if "RATIO" in col else None
        if ratio is None and inwon:
            ratio = round(apply / inwon, 2) if has_apply else None
        detail = []
        if len(rs) > 1:
            for r in rs:
                sub = [_clean(r[ci].text) for ci in label_cols]
                detail.append({"label": " / ".join(dict.fromkeys(x for x in sub if x)), "apply": _num(r[col["APPLY"]].text)})
        units.append({"label": label, "inwon": inwon, "apply": apply if has_apply else None, "ratio": ratio, "detail": detail})
    return {"caption": _clean(tbl["caption"]), "units": units, "total": total}


def parse(html):
    p = _TableParser()
    p.feed(html)
    meta = _clean(" ".join(p.meta_texts))
    m = re.search(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일\s*(\d{1,2})시\s*(\d{1,2})분\s*기준", meta)
    as_of = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d} {int(m.group(4)):02d}:{int(m.group(5)):02d}" if m else None
    m2 = re.search(r"접수마감\s*:\s*(.{4,40}?까지)", meta)
    deadline = _clean(m2.group(1)) if m2 else None
    name = p.img_alt or re.sub(r"\s*경/쟁/률.*", "", _clean(p.title))
    summary, tracks = None, []
    for t in p.tables:
        parsed = _parse_table(t)
        if not parsed:
            continue
        if summary is None and "전형별" in parsed["caption"]:
            summary = parsed
        else:
            tracks.append(parsed)
    return {"name": name, "as_of": as_of, "deadline": deadline, "summary": summary, "tracks": tracks}


def fetch(code, timeout=20):
    req = urllib.request.Request(BASE + code, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    ct = r.headers.get("Content-Type", "")
    enc = "cp949" if ("euc-kr" in ct.lower() or "cp949" in ct.lower() or not ct) else (re.search(r"charset=([\w-]+)", ct) or [None, "utf-8"])[1]
    return raw.decode(enc, errors="replace")
