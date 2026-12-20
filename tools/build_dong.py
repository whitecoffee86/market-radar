"""행정동 경계 → 시군구별 작은 위상 구조 파일 (지도에서 시군구를 열면 그 구의 동 경계를 그린다).

Usage: python3 -I build_dong.py <dong-topo.json> <geo.json> <out_dir>

입력  dong-topo.json : 행정동 경계(vuski/admdongkor ver20261001, 경위도)를 mapshaper 로 TopoJSON 으로 바꾼 것
      geo.json       : 이 사이트의 시군구 경계(2018, 투영 좌표) — 동을 어느 구에 넣을지 가른다
출력  out_dir/<시군구코드>.json : {"v":1,"a":[호],"g":{"행정동코드":[[호 번호...]...]},"n":{"코드":"동 이름"},"l":{"코드":[x,y]}}
      out_dir/index.json       : {"시군구코드": 동 수}
좌표·호 형식은 build_geo_detail.py 와 같다(1/1000 단위 정수 · 차분, 이웃 동이 호를 함께 쓴다).
"""
import json
import math
import os
import re
import sys

SRC, GEO, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
LON0, LAT0, K = 124.5, 38.75, 180.0
S = math.cos(math.radians(36.4))
Q = 1000


def shift_of(code):
    if code in ("37430", "37630"):   # 울릉군(2018 코드 · 2026 행정동 코드)
        return (-150.0, 90.0)
    if code.startswith("39"):
        return (0.0, -95.0)
    return (0.0, 0.0)


def proj(p, sh):
    return ((p[0] - LON0) * S * K + sh[0], (LAT0 - p[1]) * K + sh[1])


def dp(pts, tol):
    if len(pts) < 3:
        return pts[:]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        den = dx * dx + dy * dy
        best, bi = 0.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            if den == 0:
                d = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
                d = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d > best:
                best, bi = d, i
        if bi >= 0 and best > tol * tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def area(r):
    return sum(r[i][0] * r[(i + 1) % len(r)][1] - r[(i + 1) % len(r)][0] * r[i][1] for i in range(len(r))) / 2.0


def inside(pt, ring):
    x, y = pt
    c = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


# ── 이 사이트의 시군구 고리(투영 좌표) ──
regions = json.load(open(GEO, encoding="utf-8"))
SGG = {}
for r in regions:
    if r["t"] != "sgg":
        continue
    rings, cur = [], []
    for cmd, xs, ys in re.findall(r"([MLZ])\s*(?:(-?[\d.]+),(-?[\d.]+))?", r["d"]):
        if cmd == "M":
            if cur:
                rings.append(cur)
            cur = [(float(xs), float(ys))]
        elif cmd == "L":
            cur.append((float(xs), float(ys)))
        elif cmd == "Z" and cur:
            rings.append(cur)
            cur = []
    if cur:
        rings.append(cur)
    SGG[r["c"]] = {"rings": rings, "n": r["n"], "b": json.loads(r["b"]) if isinstance(r["b"], str) else r["b"]}


def sgg_of(pt):
    hits = [c for c, g in SGG.items() if g["b"][0] - .5 <= pt[0] <= g["b"][2] + .5 and g["b"][1] - .5 <= pt[1] <= g["b"][3] + .5
            and sum(inside(pt, ring) for ring in g["rings"]) % 2 == 1]
    return hits[0] if hits else None


# ── 행정동 TopoJSON ──
topo = json.load(open(SRC, encoding="utf-8"))
sx, sy = topo["transform"]["scale"]
tx, ty = topo["transform"]["translate"]
geoms = list(topo["objects"].values())[0]["geometries"]
polys_of = lambda g: [g["arcs"]] if g["type"] == "Polygon" else g["arcs"] if g["type"] == "MultiPolygon" else []
raw = []
for arc in topo["arcs"]:
    x = y = 0
    pts = []
    for dx, dy in arc:
        x += dx
        y += dy
        pts.append((x * sx + tx, y * sy + ty))
    raw.append(pts)


def ll_ring(ring):
    out = []
    for idx in ring:
        seg = raw[idx] if idx >= 0 else raw[~idx][::-1]
        out.extend(seg if not out else seg[1:])
    return out


# 1) 동마다 들어갈 시군구: 가장 큰 고리의 대표점이 어느 구 안에 있는가(없으면 행정동 코드 앞 5자리)
info = []
for g in geoms:
    p = g["properties"]
    cd = p["adm_cd"]
    sh0 = shift_of(cd[:5])
    best = max((ll_ring(poly[0]) for poly in polys_of(g)), key=lambda r: abs(area(r)), default=None)
    if not best:
        info.append(None)
        continue
    pr = [proj(q, sh0) for q in best]
    a = area(pr)
    cx = sum((pr[i][0] + pr[i - 1][0]) * (pr[i - 1][0] * pr[i][1] - pr[i][0] * pr[i - 1][1]) for i in range(len(pr))) / (6 * a) if a else pr[0][0]
    cy = sum((pr[i][1] + pr[i - 1][1]) * (pr[i - 1][0] * pr[i][1] - pr[i][0] * pr[i - 1][1]) for i in range(len(pr))) / (6 * a) if a else pr[0][1]
    lab = (cx, cy)
    if not inside(lab, pr):                     # 오목한 동: 가로선으로 안쪽 점을 다시 찾는다
        xs = sorted(x1 + (cy - y1) * (x2 - x1) / (y2 - y1) for (x1, y1), (x2, y2) in zip(pr, pr[1:] + pr[:1]) if (y1 > cy) != (y2 > cy))
        if len(xs) >= 2:
            w = max(range(0, len(xs) - 1, 2), key=lambda i: xs[i + 1] - xs[i])
            lab = ((xs[w] + xs[w + 1]) / 2, cy)
    code = sgg_of(lab)
    how = "점"
    if not code and cd[:5] in SGG:
        code, how = cd[:5], "코드"
    if not code:                                 # 바닷가라 대표점이 2018 경계 밖: 가장 가까운 구
        near = lambda c: min(math.hypot(x - lab[0], y - lab[1]) for r in SGG[c]["rings"] for x, y in r[::3])
        code, how = min(SGG, key=near), "가까움"
    info.append({"cd": cd, "nm": p["adm_nm"].split()[-1], "sgg": code, "lab": lab, "how": how, "sh": sh0})

miss = [i["cd"] + " " + geoms[k]["properties"]["adm_nm"] for k, i in enumerate(info) if i and not i["sgg"]]
code_cnt = sum(1 for i in info if i and i["how"] != "점")

# 2) 허용 오차: 그 시군구를 화면 가득 볼 때 1px 안팎
gtol = {}
for c, g in SGG.items():
    b = g["b"]
    gtol[c] = max(0.002, min(0.02, max(b[2] - b[0], b[3] - b[1]) / 1600.0))
users = {}
for k, g in enumerate(geoms):
    if not info[k] or not info[k]["sgg"]:
        continue
    for poly in polys_of(g):
        for ring in poly:
            for idx in ring:
                users.setdefault(idx if idx >= 0 else ~idx, set()).add(k)
arcs = []
for i, a in enumerate(raw):
    us = users.get(i, set())
    sh = info[next(iter(us))]["sh"] if us else (0.0, 0.0)
    tol = min([gtol[info[u]["sgg"]] for u in us] or [0.02])
    pts = dp([proj(p, sh) for p in a], tol)
    qq = [(round(x * Q), round(y * Q)) for x, y in pts]
    dd = [qq[0]]
    for p in qq[1:]:
        if p != dd[-1]:
            dd.append(p)
    if len(dd) == 1:
        dd.append(dd[0])
    arcs.append(dd)


def ring_q(ring):
    out = []
    for idx in ring:
        seg = arcs[idx] if idx >= 0 else arcs[~idx][::-1]
        out.extend(seg if not out else seg[1:])
    return out


# 3) 시군구별 파일
by = {}
for k, g in enumerate(geoms):
    i = info[k]
    if not i or not i["sgg"]:
        continue
    min_a = (gtol[i["sgg"]] * 3 * Q) ** 2
    rings = []
    for poly in polys_of(g):
        if abs(area(ring_q(poly[0]))) < min_a:
            continue
        for ri, ring in enumerate(poly):
            if ri and abs(area(ring_q(ring))) < min_a:
                continue
            rings.append(list(ring))
    if rings:
        by.setdefault(i["sgg"], {})[i["cd"]] = (rings, i["nm"], [round(i["lab"][0], 3), round(i["lab"][1], 3)])

os.makedirs(OUT, exist_ok=True)
index, total = {}, 0
for c, d in sorted(by.items()):
    used = sorted({idx if idx >= 0 else ~idx for rings, _, _ in d.values() for r in rings for idx in r})
    local = {a: n for n, a in enumerate(used)}
    A = []
    for a in used:
        p = arcs[a]
        f = [p[0][0], p[0][1]]
        for j in range(1, len(p)):
            f += [p[j][0] - p[j - 1][0], p[j][1] - p[j - 1][1]]
        A.append(f)
    doc = {"v": 1, "src": "vuski/admdongkor ver20261001 (행정동)", "a": A,
           "g": {cd: [[local[x] if x >= 0 else ~local[~x] for x in r] for r in rings] for cd, (rings, _, _) in d.items()},
           "n": {cd: nm for cd, (_, nm, _) in d.items()}, "l": {cd: lab for cd, (_, _, lab) in d.items()}}
    fn = os.path.join(OUT, c + ".json")
    with open(fn, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    index[c] = len(d)
    total += os.path.getsize(fn)
with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
    json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
print(f"행정동 {len(geoms)} · 시군구 {len(by)}곳 · 동 {sum(index.values())} · 코드·가까움으로 넣음 {code_cnt} · 못 넣음 {len(miss)} {miss[:8]} · 합계 {total // 1024} KB")
no = [c for c in SGG if c not in by]
print("동이 없는 시군구:", [(c, SGG[c]['n']) for c in no][:20])
