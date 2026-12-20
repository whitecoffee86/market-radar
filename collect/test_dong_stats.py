"""동별 실거래 시험: 좌표로 동 넣기, 좌표 없는 단지는 법정동 다수결, 해제 거래 빼기, 3개월·1년 변화 셈."""
import json, math, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp()
data, geod = os.path.join(tmp, "data"), os.path.join(tmp, "geo")
os.makedirs(os.path.join(data, "trades", "99001"))
os.makedirs(geod)
S = math.cos(math.radians(36.4))
P = lambda lon, lat: ((lon - 124.5) * S * 180, (38.75 - lat) * 180)


def sq(x0, y0, x1, y1):  # 닫힌 고리 하나짜리 호 → 1/1000 차분
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    q = [(round(x * 1000), round(y * 1000)) for x, y in pts]
    f = [q[0][0], q[0][1]]
    for a, b in zip(q, q[1:]):
        f += [b[0] - a[0], b[1] - a[1]]
    return f


ax, ay = P(127.00, 37.50)
bx, by = P(127.02, 37.50)
json.dump({"v": 1, "a": [sq(ax - 1, ay - 1, ax + 1, ay + 1), sq(bx - 1, by - 1, bx + 1, by + 1)],
           "g": {"9900101": [[0]], "9900102": [[1]]}, "n": {"9900101": "가1동", "9900102": "나동"}, "l": {}},
          open(os.path.join(geod, "99001.json"), "w"), ensure_ascii=False)
json.dump({"pos": {"99001|A": [127.00, 37.50], "99001|B": [127.02, 37.50], "99001|C": [127.001, 37.501]}},
          open(os.path.join(data, "apt_geo.json"), "w"))
# 기준 달: 2026-12-20 에서 30일 전(11/20)의 지난달 → 202610. 최근 3개월 08~10, 직전 05~07, 1년 전 202508~10
apts = [["A", "가단지", "가동", "1", 2000, ""], ["B", "나단지", "나동", "2", 2000, ""], ["C", "다단지", "가동", "3", 2000, ""], ["D", "라단지", "가동", "4", 2000, ""]]
rows26 = [
    [0, 801, 84, 5, 110000, 0], [0, 902, 84, 5, 110000, 0], [0, 1003, 84, 7, 999999, 1],   # A 최근: 11만, 해제 1건
    [0, 601, 84, 5, 100000, 0], [0, 702, 84, 5, 100000, 0],                              # A 직전: 10만
    [1, 815, 59, 3, 50000, 0], [1, 515, 59, 3, 50000, 0],                                  # B 그대로
    [3, 920, 84, 9, 66000, 0], [3, 620, 84, 9, 60000, 0],                                  # D(좌표 없음 → 가1동) +10%
    [2, 1110, 84, 2, 120000, 0],                                                           # 기준 달 뒤라 빠짐
]
rows25 = [[0, 815, 84, 5, 88000, 0], [0, 905, 84, 5, 88000, 0], [3, 1001, 84, 9, 60000, 0]]
for yr, rows in ((2026, rows26), (2025, rows25)):
    json.dump({"v": 1, "geo": "99001", "year": yr, "apts": apts, "rows": rows}, open(os.path.join(data, "trades", "99001", f"{yr}.json"), "w"), ensure_ascii=False)
env = dict(os.environ, DONG_DATA_DIR=data, DONG_GEO_DIR=geod, DONG_NOW="2026-12-20T12:00:00+09:00")
r = subprocess.run([sys.executable, os.path.join(HERE, "dong_stats.py")], env=env, capture_output=True, text=True, timeout=60)
if r.returncode:
    print(r.stdout, r.stderr)
    sys.exit("dong_stats.py 실패")
d = json.load(open(os.path.join(data, "dong_stats.json"), encoding="utf-8"))
fails = []
ck = lambda c, m: c or fails.append(m)
ck(d["last"] == "202610" and d["months"][0] == "202411" and len(d["months"]) == 24, f"달 {d['last']} {d['months'][0]}")
g = d["g"].get("99001", {})
a, b = g.get("9900101"), g.get("9900102")
ck(a and b, f"두 동 모두 {list(g)}")
ck(d["cover"] == {"좌표": 3, "법정동": 1}, f"넣기 {d['cover']}")
ck(a[4] == 3 and b[4] == 1, f"단지 수 {a[4]} {b[4]}")
ck(sum(a[0][-3:]) == 3 and sum(a[0]) == 9, f"가1동 건수 {a[0][-6:]} 합 {sum(a[0])}")   # 해제·기준 달 뒤 거래 빠짐
# 가1동 3개월: A 11만/10만(짝 2) + D 6.6만/6만(짝 1) → 가중 로그 평균 = +10%
ck(abs(a[1] - 10.0) < 0.01 and a[5] == 3, f"3개월 변화 {a[1]} 짝 {a[5]}")
e12 = (math.exp((2 * math.log(1.25) + math.log(1.1)) / 3) - 1) * 100   # A 11만/8.8만(짝 2) · D 6.6만/6만(짝 1)
ck(abs(a[2] - e12) < 0.01 and a[6] == 3, f"1년 변화 {a[2]} 짝 {a[6]} (기대 {e12:.2f})")
ck(b[1] == 0.0 and b[2] is None, f"나동 {b[1]} {b[2]}")
if fails:
    print("동 시험 실패:\n - " + "\n - ".join(fails))
    sys.exit(1)
print("동 시험 통과 · " + r.stdout.strip().splitlines()[-1])
