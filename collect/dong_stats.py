#!/usr/bin/env python3
"""행정동별 실거래 흐름 → data/dong_stats.json (지도에서 시군구를 열면 동을 칠할 때 쓴다)

부동산원 지수는 동 단위가 없어서, 국토부 아파트 매매 실거래로 동마다 셈한다.
- 단지를 행정동에 넣기: 단지 좌표(data/apt_geo.json)가 어느 동 경계(geo/dong/<구>.json) 안에 있는가.
  좌표가 아직 없는 단지는 같은 구·같은 법정동 단지들이 가장 많이 들어간 행정동으로 넣는다.
- 기준 달 L: 오늘에서 30일 전의 지난달(신고 기한이 끝난 달). 해제된 거래는 뺀다.
- n   : L까지 24개월 달마다 거래 건수
- p3  : 최근 3개월(L-2~L) ↔ 직전 3개월, 같은 단지·같은 전용면적끼리 3.3㎡당 가운데값을 견준 변화(%) — 거래 짝 가중 평균
- p12 : 최근 3개월 ↔ 1년 전 같은 3개월, 같은 방식
- ppy : 최근 6개월 3.3㎡당 가운데값(만원, 전용 기준)
- k   : 동에 들어간 단지 수,  w3·w12 : 변화를 셈한 거래 짝 수(적으면 화면에서 회색)

환경 변수: DONG_DATA_DIR, DONG_GEO_DIR, DONG_NOW (시험용)
"""
import datetime as dt
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DONG_DATA_DIR") or HERE.parent / "data")
GEOD = Path(os.environ.get("DONG_GEO_DIR") or HERE.parent / "geo" / "dong")
KST = dt.timezone(dt.timedelta(hours=9))
LON0, LAT0, K = 124.5, 38.75, 180.0
S = math.cos(math.radians(36.4))
PY = 3.3058


def log(m):
    print(m, flush=True)


def proj(lon, lat, geo):
    x, y = (lon - LON0) * S * K, (LAT0 - lat) * K
    if geo == "37430":
        return x - 150, y + 90
    if geo.startswith("39"):
        return x, y - 95
    return x, y


def inside(pt, ring):
    x, y = pt
    c = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def dong_polys(geo):
    p = GEOD / (geo + ".json")
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    A = []
    for f in d["a"]:
        x = y = 0
        pts = []
        for i in range(0, len(f), 2):
            x += f[i]
            y += f[i + 1]
            pts.append((x / 1000, y / 1000))
        A.append(pts)
    out = {}
    for cd, rings in d["g"].items():
        rr = []
        for r in rings:
            pts = []
            for idx in r:
                seg = A[idx] if idx >= 0 else A[~idx][::-1]
                pts.extend(seg if not pts else seg[1:])
            rr.append(pts)
        xs = [p[0] for r in rr for p in r]
        ys = [p[1] for r in rr for p in r]
        out[cd] = (rr, (min(xs), min(ys), max(xs), max(ys)))
    return out


def which(pt, polys):
    for cd, (rr, b) in polys.items():
        if b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3] and sum(inside(pt, r) for r in rr) % 2 == 1:
            return cd
    return None


def months_back(last, n):
    y, m = int(last[:4]), int(last[4:])
    out = []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def change(A, B):
    """A·B: {(단지, 면적): [평당가...]} — 같은 열쇠끼리 가운데값 비율의 로그를 거래 짝 수로 가중 평균"""
    num = den = 0.0
    for key, a in A.items():
        b = B.get(key)
        if not b:
            continue
        w = min(len(a), len(b))
        num += w * math.log(statistics.median(a) / statistics.median(b))
        den += w
    return (round((math.exp(num / den) - 1) * 100, 2) if den else None), int(den)


def main():
    now = dt.datetime.fromisoformat(os.environ["DONG_NOW"]) if os.environ.get("DONG_NOW") else dt.datetime.now(KST)
    d30 = now - dt.timedelta(days=30)
    y, m = d30.year, d30.month - 1
    if m == 0:
        y, m = y - 1, 12
    last = f"{y}{m:02d}"
    months = months_back(last, 24)
    mi = {mm: i for i, mm in enumerate(months)}
    w_now, w_prev, w_year = set(months[-3:]), set(months[-6:-3]), set(months_back(months_back(last, 13)[0], 3))
    w_ppy = set(months[-6:])
    years = sorted({int(mm[:4]) for mm in months})
    pos = {}
    try:
        pos = json.loads((DATA / "apt_geo.json").read_text(encoding="utf-8")).get("pos", {})
    except (OSError, ValueError):
        log("단지 좌표 파일이 없어 법정동 이름으로만 넣습니다.")
    tdir = DATA / "trades"
    geos = sorted(p.name for p in tdir.iterdir() if p.is_dir()) if tdir.exists() else []
    out, cover = {}, Counter()
    for geo in geos:
        polys = dong_polys(geo)
        if not polys:
            continue
        apts, rows = {}, []
        for yr in years:
            f = tdir / geo / f"{yr}.json"
            if not f.exists():
                continue
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            ids = [a[0] for a in d["apts"]]
            for a in d["apts"]:
                apts[a[0]] = a
            for r in d["rows"]:
                mm = f"{yr}{r[1] // 100:02d}"
                if mm in mi and not (r[5] & 1):
                    rows.append((ids[r[0]], mm, float(r[2]), r[4]))
        # 단지 → 행정동
        dong_of, vote = {}, defaultdict(Counter)
        for aid, a in apts.items():
            p = pos.get(geo + "|" + aid)
            if p:
                cd = which(proj(p[0], p[1], geo), polys)
                if cd:
                    dong_of[aid] = cd
                    vote[a[2]][cd] += 1
                    cover["좌표"] += 1
        for aid, a in apts.items():
            if aid not in dong_of and vote.get(a[2]):
                dong_of[aid] = vote[a[2]].most_common(1)[0][0]
                cover["법정동"] += 1
            elif aid not in dong_of:
                cover["못 넣음"] += 1
        agg = defaultdict(lambda: {"n": [0] * 24, "A": defaultdict(list), "B": defaultdict(list), "C": defaultdict(list), "P": [], "k": set()})
        for aid, cd in dong_of.items():
            agg[cd]["k"].add(aid)
        for aid, mm, area, price in rows:
            cd = dong_of.get(aid)
            if not cd or area <= 0:
                continue
            g = agg[cd]
            g["n"][mi[mm]] += 1
            v = price / area * PY
            key = (aid, round(area))
            if mm in w_now:
                g["A"][key].append(v)
            elif mm in w_prev:
                g["B"][key].append(v)
            if mm in w_year:
                g["C"][key].append(v)
            if mm in w_ppy:
                g["P"].append(v)
        res = {}
        for cd in polys:
            g = agg.get(cd)
            if not g:
                continue
            p3, w3 = change(g["A"], g["B"])
            p12, w12 = change(g["A"], g["C"])
            res[cd] = [g["n"], p3, p12, round(statistics.median(g["P"])) if g["P"] else None, len(g["k"]), w3, w12]
        if res:
            out[geo] = res
    doc = {"v": 1, "asof": now.isoformat(timespec="seconds"), "last": last, "months": months,
           "cols": ["달마다 거래 건수(24개월)", "3개월 변화 %", "1년 변화 %", "3.3㎡당 만원(최근 6개월)", "단지 수", "3개월 짝 수", "1년 짝 수"],
           "note": "국토부 아파트 매매 실거래, 행정동 경계(vuski/admdongkor 2026.10). 변화는 같은 단지·같은 전용면적끼리 3.3㎡당 가운데값 비교.",
           "cover": dict(cover), "g": out}
    (DATA / "dong_stats.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    nd = sum(len(v) for v in out.values())
    log(f"동별 실거래: 시군구 {len(out)} · 동 {nd} · 기준 달 {last} · 단지 넣기 {dict(cover)}")


if __name__ == "__main__":
    sys.exit(main())
