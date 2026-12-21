"""공원 모양 받기 (오픈스트리트맵 leisure=park)

지도에 공원을 연한 초록 면으로 그리려고, 남한의 공원 경계를 받아 줄인 뒤
위도·경도 0.5도 칸마다 파일 하나로 나눠 poi/parks/ 에 둔다. 화면은 보이는 칸만 불러온다.

  poi/parks/index.json   {"v":1,"at":…,"cells":{"254_74":[개수, 가장 큰 넓이], …}}
  poi/parks/<칸>.json     {"p":[[이름, 넓이㎡, 라벨경도, 라벨위도, [경도,위도,경도,위도,…]], …]}

키가 필요 없다. 지도 데이터 © OpenStreetMap contributors (ODbL).
"""
import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import poi as P  # noqa: E402  (Overpass 호출, 남한 판정, 선 줄이기를 같이 쓴다)

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "poi" / "parks"
KST = dt.timezone(dt.timedelta(hours=9))
MIN_AREA = 1500            # ㎡. 이보다 작은 쌈지·어린이공원 조각은 뺀다
MAX_AREA = 8_000_000       # ㎡. 국립·도립공원처럼 산 전체를 덮는 것은 뺀다
CELL = 0.5                 # 도


def area_m2(ring):
    """[(경도,위도),…] 닫힌 고리의 넓이(㎡, 평면 어림)"""
    if len(ring) < 3:
        return 0.0
    lat0 = sum(y for _, y in ring) / len(ring)
    kx, ky = 111320 * math.cos(math.radians(lat0)), 111320
    s = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        s += (x0 * kx) * (y1 * ky) - (x1 * kx) * (y0 * ky)
    return abs(s) / 2


def label_pt(ring):
    """라벨 자리: 넓이 가중 무게중심(고리 밖으로 나가면 꼭짓점 평균)"""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-14:
        return sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring)
    cx, cy = cx / (3 * a), cy / (3 * a)
    if not inside(cx, cy, ring):
        return sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring)
    return cx, cy


def inside(x, y, ring):
    c = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            c = not c
    return c


def join_rings(parts):
    """관계의 바깥 테두리 조각(way 여러 개)을 끝점끼리 이어 닫힌 고리들로"""
    parts = [list(p) for p in parts if len(p) >= 2]
    rings = []
    while parts:
        cur = parts.pop(0)
        grew = True
        while cur[0] != cur[-1] and grew:
            grew = False
            for i, p in enumerate(parts):
                if p[0] == cur[-1]:
                    cur += p[1:]
                elif p[-1] == cur[-1]:
                    cur += p[::-1][1:]
                elif p[-1] == cur[0]:
                    cur = p[:-1] + cur
                elif p[0] == cur[0]:
                    cur = p[::-1][:-1] + cur
                else:
                    continue
                parts.pop(i)
                grew = True
                break
        if cur[0] == cur[-1] and len(cur) >= 4:
            rings.append(cur[:-1])
    return rings


def simplify_ring(ring, tol):
    """닫힌 고리 줄이기: 시작점에서 가장 먼 점으로 둘로 나눠 각각 줄인다(양 끝이 같은 점이면 한 번에 줄일 수 없다)"""
    x0, y0 = ring[0]
    far = max(range(len(ring)), key=lambda i: (ring[i][0] - x0) ** 2 + (ring[i][1] - y0) ** 2)
    if far == 0:
        return []
    a = P.simplify(ring[:far + 1], tol)
    b = P.simplify(ring[far:] + [ring[0]], tol)
    return a[:-1] + b[:-1]


def park_rings(elements):
    """Overpass 결과(out geom) → [(이름, 고리)]"""
    out, seen = [], set()
    for e in elements:
        t = e.get("tags") or {}
        if t.get("leisure") != "park":
            continue
        key = (e["type"], e["id"])
        if key in seen:
            continue
        seen.add(key)
        name = (t.get("name:ko") or t.get("name") or "").strip()
        if e["type"] == "way":
            g = [(p["lon"], p["lat"]) for p in e.get("geometry") or []]
            if len(g) >= 4 and g[0] == g[-1]:
                out.append((name, g[:-1]))
        elif e["type"] == "relation":
            parts = [[(p["lon"], p["lat"]) for p in m.get("geometry") or []]
                     for m in e.get("members", []) if m.get("type") == "way" and m.get("role", "outer") in ("outer", "")]
            for r in join_rings(parts):
                out.append((name, r))
    return out


def build(elements):
    """→ {칸: [[이름, 넓이, 라벨경도, 라벨위도, [평평한 좌표]], …]}"""
    cells, dup = {}, set()
    for name, ring in park_rings(elements):
        a = area_m2(ring)
        if a < MIN_AREA or a > MAX_AREA:
            continue
        lx, ly = label_pt(ring)
        if not P.in_south(lx, ly):
            continue
        sig = (round(lx, 4), round(ly, 4), round(a, -2))
        if sig in dup:                       # 같은 공원이 way와 관계로 두 번 올라온 경우
            continue
        dup.add(sig)
        tol = min(20.0, max(2.5, math.sqrt(a) / 30))
        g = simplify_ring(ring, tol)
        if len(g) < 3:
            continue
        flat = [v for x, y in g for v in (round(x, 5), round(y, 5))]
        k = f"{int(math.floor(lx / CELL))}_{int(math.floor(ly / CELL))}"
        cells.setdefault(k, []).append([name, int(round(a)), round(lx, 5), round(ly, 5), flat])
    for v in cells.values():
        v.sort(key=lambda r: -r[1])
    return cells


def fetch():
    els, seen = [], set()
    for b in P.BOXES + P.EXTRA_BOXES:
        P.log(f"  공원 {P.bb(b)}")
        ql = (f'[out:json][timeout:180];(way["leisure"="park"]({P.bb(b)});'
              f'rel["leisure"="park"]["type"="multipolygon"]({P.bb(b)}););out geom qt;')
        for e in P.overpass(ql):
            k = (e["type"], e["id"])
            if k not in seen:
                seen.add(k)
                els.append(e)
        time.sleep(2)
    return els


def save(cells):
    DIR.mkdir(parents=True, exist_ok=True)
    for f in DIR.glob("*.json"):
        f.unlink()
    total = 0
    for k, rows in sorted(cells.items()):
        txt = json.dumps({"p": rows}, ensure_ascii=False, separators=(",", ":"))
        (DIR / f"{k}.json").write_text(txt + "\n", encoding="utf-8")
        total += len(txt.encode())
    idx = {"v": 1, "src": "© OpenStreetMap 기여자", "at": dt.datetime.now(KST).strftime("%Y-%m-%d"), "cell": CELL,
           "note": "칸 이름 = floor(경도/0.5)_floor(위도/0.5) → [공원 수, 가장 큰 넓이㎡]",
           "cells": {k: [len(v), v[0][1]] for k, v in sorted(cells.items())}}
    (DIR / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return total


def main():
    P.log("공원(오픈스트리트맵)")
    els = fetch()
    cells = build(els)
    n = sum(len(v) for v in cells.values())
    if n < 1000 and not os.environ.get("PARKS_ALLOW_FEW"):
        P.log(f"::warning::공원이 {n}곳뿐 — 받다 만 것으로 보고 지난 파일을 둡니다")
        return 0
    size = save(cells)
    big = sorted((r for v in cells.values() for r in v), key=lambda r: -r[1])[:8]
    P.log(f"저장: 공원 {n:,}곳 · 칸 {len(cells)}개 · {size // 1024:,}KB · 호출 {P.CALLS}회")
    P.log("  큰 공원: " + ", ".join(f"{r[0] or '(이름 없음)'} {r[1] / 10000:.0f}ha" for r in big))
    return 0


if __name__ == "__main__":
    sys.exit(main())
