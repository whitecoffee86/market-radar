"""시도별 상세 경계 파일 만들기 (통계청 2018 시군구 원본 해상도 TopoJSON → 작은 위상 구조 JSON).

Usage: python3 -I build_geo_detail.py <muni-topo.json> <out_dir>

out_dir/<시도코드>.json : {"a": [호(arc) 좌표, 1/1000 단위 정수 · 차분], "g": {"시군구코드": [[호 번호...], ...]}}
out_dir/outline.json    : 같은 형식, "g" 는 시도 코드별 외곽선
호 번호가 음수(~i)면 거꾸로 따라간다(TopoJSON 과 같음). 이웃 구가 같은 호를 쓰므로
화면에서 호마다 곡선으로 다듬어도 경계가 어긋나지 않는다.
"""
import json
import math
import os
import sys

SRC, OUT = sys.argv[1], sys.argv[2]
LON0, LAT0, K = 124.5, 38.75, 180.0
S = math.cos(math.radians(36.4))
Q = 1000  # 좌표 정밀도: 1/1000 단위(약 0.6 m)


def shift_of(code):
    if code == "37430":
        return (-150.0, 90.0)
    if code.startswith("39"):
        return (0.0, -95.0)
    return (0.0, 0.0)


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
                t = ((px - ax) * dx + (py - ay) * dy) / den
                t = 0 if t < 0 else 1 if t > 1 else t
                d = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d > best:
                best, bi = d, i
        if bi >= 0 and best > tol * tol:
            keep[bi] = True
            stack.append((a, bi))
            stack.append((bi, b))
    return [p for p, k in zip(pts, keep) if k]


def area(r):
    s = 0.0
    for i in range(len(r)):
        x1, y1 = r[i]
        x2, y2 = r[(i + 1) % len(r)]
        s += x1 * y2 - x2 * y1
    return s / 2.0


topo = json.load(open(SRC, encoding="utf-8"))
sx, sy = topo["transform"]["scale"]
tx, ty = topo["transform"]["translate"]
geoms = list(topo["objects"].values())[0]["geometries"]


def polys_of(g):
    return [g["arcs"]] if g["type"] == "Polygon" else g["arcs"] if g["type"] == "MultiPolygon" else []


# 1) 호 풀기(투영 전 경위도)
raw = []
for arc in topo["arcs"]:
    x = y = 0
    pts = []
    for dx, dy in arc:
        x += dx
        y += dy
        pts.append((x * sx + tx, y * sy + ty))
    raw.append(pts)

# 2) 호마다 쓰는 시군구 · 이동(제주·울릉) · 허용 오차
users = {}
for gi, g in enumerate(geoms):
    for poly in polys_of(g):
        for ring in poly:
            for idx in ring:
                users.setdefault(idx if idx >= 0 else ~idx, set()).add(gi)


def proj(p, sh):
    return ((p[0] - LON0) * S * K + sh[0], (LAT0 - p[1]) * K + sh[1])


gtol = []
for g in geoms:
    sh = shift_of(g["properties"]["code"])
    pts = [proj(p, sh) for poly in polys_of(g) for ring in poly for idx in ring for p in raw[idx if idx >= 0 else ~idx]]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ext = max(max(xs) - min(xs), max(ys) - min(ys))
    gtol.append(max(0.006, min(0.04, ext / 1100.0)))   # 그 구를 화면 가득 볼 때 1~2 px

arcs = []
for i, a in enumerate(raw):
    us = users.get(i, set())
    shs = {shift_of(geoms[u]["properties"]["code"]) for u in us} or {(0.0, 0.0)}
    assert len(shs) == 1, (i, shs)
    sh = shs.pop()
    tol = min([gtol[u] for u in us] or [0.04])
    pts = dp([proj(p, sh) for p in a], tol)
    q = [(round(x * Q), round(y * Q)) for x, y in pts]
    dd = [q[0]]
    for p in q[1:]:
        if p != dd[-1]:
            dd.append(p)
    if len(dd) == 1:
        dd.append(dd[0])
    arcs.append(dd)


def ring_pts(ring):
    out = []
    for idx in ring:
        seg = arcs[idx] if idx >= 0 else arcs[~idx][::-1]
        out.extend(seg if not out else seg[1:])
    return out


# 3) 시군구별 고리(작은 섬은 뺀다)
sgg = {}
for gi, g in enumerate(geoms):
    code = g["properties"]["code"]
    min_a = (gtol[gi] * 5 * Q) ** 2
    rings = []
    for poly in polys_of(g):
        if abs(area(ring_pts(poly[0]))) < min_a:
            continue
        for ri, ring in enumerate(poly):
            if ri and abs(area(ring_pts(ring))) < min_a:
                continue
            rings.append(list(ring))
    sgg[code] = rings


def pack(rings_by_code, src=None):
    src = src or arcs
    used = sorted({idx if idx >= 0 else ~idx for rings in rings_by_code.values() for r in rings for idx in r})
    local = {a: i for i, a in enumerate(used)}
    A = []
    for a in used:
        p = src[a]
        f = [p[0][0], p[0][1]]
        for j in range(1, len(p)):
            f += [p[j][0] - p[j - 1][0], p[j][1] - p[j - 1][1]]
        A.append(f)
    G = {c: [[local[i] if i >= 0 else ~local[~i] for i in r] for r in rings] for c, rings in rings_by_code.items()}
    return {"a": A, "g": G}


os.makedirs(OUT, exist_ok=True)
sizes = {}
by_sido = {}
for c, rings in sgg.items():
    by_sido.setdefault(c[:2], {})[c] = rings
for s, d in sorted(by_sido.items()):
    fn = os.path.join(OUT, s + ".json")
    with open(fn, "w", encoding="utf-8") as f:
        json.dump(pack(d), f, separators=(",", ":"))
    sizes[s] = os.path.getsize(fn)

# 4) 시도 외곽선: 같은 시도 안에서 한 번만 쓰인 호를 이어 고리로
outline = {}
for s, d in by_sido.items():
    cnt = {}
    for rings in d.values():
        for r in rings:
            for idx in r:
                a = idx if idx >= 0 else ~idx
                cnt[a] = cnt.get(a, 0) + 1
    edges = [idx for rings in d.values() for r in rings for idx in r if cnt[idx if idx >= 0 else ~idx] == 1]
    start = lambda i: arcs[i][0] if i >= 0 else arcs[~i][-1]
    end = lambda i: arcs[i][-1] if i >= 0 else arcs[~i][0]
    by_start = {}
    for e in edges:
        by_start.setdefault(start(e), []).append(e)
    seen, rings = set(), []
    for e in edges:
        if e in seen:
            continue
        ring, cur = [], e
        while cur is not None and cur not in seen:
            seen.add(cur)
            ring.append(cur)
            if end(cur) == start(e):
                break
            nxt = [x for x in by_start.get(end(cur), []) if x not in seen]
            cur = nxt[0] if nxt else None
        rings.append(ring)
    outline[s] = rings
# 외곽선은 다른 시도를 배경으로 깔 때만 쓴다: 해안(한 구만 쓰는 호)은 더 거칠게, 작은 섬은 뺀다.
# 이웃 시도와 맞닿는 육지 경계 호는 상세 파일과 똑같이 둬서 경계가 맞는다.
coarse = list(arcs)
for i, a in enumerate(raw):
    us = users.get(i, set())
    if len(us) == 1:
        sh = shift_of(geoms[next(iter(us))]["properties"]["code"])
        pts = dp([proj(p, sh) for p in a], 0.06)
        coarse[i] = [(round(x * Q), round(y * Q)) for x, y in pts]


def ring_pts2(ring):
    out = []
    for idx in ring:
        seg = coarse[idx] if idx >= 0 else coarse[~idx][::-1]
        out.extend(seg if not out else seg[1:])
    return out


outline = {s: [r for r in rings if abs(area(ring_pts2(r))) >= (1.0 * Q) ** 2] for s, rings in outline.items()}
fn = os.path.join(OUT, "outline.json")
with open(fn, "w", encoding="utf-8") as f:
    json.dump(pack(outline, coarse), f, separators=(",", ":"))
sizes["outline"] = os.path.getsize(fn)
print({k: round(v / 1024) for k, v in sizes.items()}, "KB · 합계", round(sum(sizes.values()) / 1024), "KB")
print("영통구 점 수", sum(len(ring_pts(r)) for r in sgg["31014"]))
