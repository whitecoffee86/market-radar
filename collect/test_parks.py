"""collect/parks.py 시험 (인터넷 없이 가짜 Overpass 결과로)"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parks  # noqa: E402


def sq(x0, y0, d, n=8):
    """한 변 d도인 정사각형 테두리(점 여러 개)"""
    pts = []
    for i in range(n):
        pts.append((x0 + d * i / n, y0))
    for i in range(n):
        pts.append((x0 + d, y0 + d * i / n))
    for i in range(n):
        pts.append((x0 + d - d * i / n, y0 + d))
    for i in range(n):
        pts.append((x0, y0 + d - d * i / n))
    return pts + [pts[0]]


def way(i, pts, **tags):
    return {"type": "way", "id": i, "tags": {"leisure": "park", **tags}, "geometry": [{"lon": x, "lat": y} for x, y in pts]}


big = sq(127.10, 37.51, 0.01)                 # 약 880m × 1110m → 약 98ha
els = [
    way(1, big, name="올림픽공원"),
    way(2, sq(127.05, 37.50, 0.0002), name="쌈지"),                 # 약 18m 변 → 300㎡: 빠짐
    way(3, sq(127.30, 39.00, 0.01), name="북쪽"),                   # 북한: 빠짐
    way(4, sq(127.20, 37.40, 0.05), name="산 전체"),                # 약 2,000ha: 너무 큼, 빠짐
    way(5, [(127.0, 37.0), (127.01, 37.0), (127.01, 37.01)], name="안 닫힘"),   # 닫히지 않은 선: 빠짐
    {"type": "way", "id": 6, "tags": {"leisure": "garden"}, "geometry": [{"lon": x, "lat": y} for x, y in big]},
]
# 관계: 바깥 테두리가 두 조각(순서·방향 뒤섞임)
r = sq(126.90, 37.55, 0.006)
half = len(r) // 2
els.append({"type": "relation", "id": 9, "tags": {"leisure": "park", "type": "multipolygon", "name": "서울숲"},
            "members": [{"type": "way", "ref": 91, "role": "outer", "geometry": [{"lon": x, "lat": y} for x, y in r[half:][::-1]]},
                        {"type": "way", "ref": 92, "role": "outer", "geometry": [{"lon": x, "lat": y} for x, y in r[:half + 1]]},
                        {"type": "way", "ref": 93, "role": "inner", "geometry": [{"lon": x, "lat": y} for x, y in sq(126.902, 37.552, 0.001)]}]})
els.append(dict(els[0]))                       # 같은 것이 두 번

cells = parks.build(els)
rows = [r for v in cells.values() for r in v]
names = sorted(r[0] for r in rows)
assert names == ["서울숲", "올림픽공원"], names
olp = next(r for r in rows if r[0] == "올림픽공원")
assert 900_000 < olp[1] < 1_050_000, olp[1]
assert abs(olp[2] - 127.105) < 0.001 and abs(olp[3] - 37.515) < 0.001, olp[2:4]
assert len(olp[4]) == 8, len(olp[4])          # 정사각형은 꼭짓점 4개로 줄어든다
k = f"{int(127.105 // 0.5)}_{int(37.515 // 0.5)}"
assert k in cells, cells.keys()
sf = next(r for r in rows if r[0] == "서울숲")
assert 300_000 < sf[1] < 450_000, sf[1]

assert parks.join_rings([[(0, 0), (1, 0)], [(1, 1), (1, 0)], [(0, 1), (1, 1)], [(0, 0), (0, 1)]]) == [[(0, 0), (1, 0), (1, 1), (0, 1)]]
assert parks.inside(0.5, 0.5, [(0, 0), (1, 0), (1, 1), (0, 1)])
cx, cy = parks.label_pt([(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)])     # ㄱ자: 무게중심이 안쪽이면 그대로
assert parks.inside(cx, cy, [(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)]) or (cx, cy) == (5 / 3, 5 / 3)

with tempfile.TemporaryDirectory() as d:
    parks.DIR = Path(d) / "parks"
    parks.save(cells)
    idx = json.loads((parks.DIR / "index.json").read_text(encoding="utf-8"))
    assert set(idx["cells"]) == set(cells), idx
    one = json.loads((parks.DIR / f"{k}.json").read_text(encoding="utf-8"))
    assert one["p"][0][0] in ("올림픽공원", "서울숲"), one
print("ok: 공원", len(rows), "곳 ·", len(cells), "칸")
