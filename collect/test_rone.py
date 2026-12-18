"""부동산원 수집 시험: 가짜 API 로 지역 맞추기, 페이지 나눠 받기, 이어 받기, 차분 저장을 확인."""
import json, os, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ["전국", "수도권", "서울", "서울>강북지역>도심권>종로구", "경기>경부2권>수원시", "경기>경부2권>수원시>영통구", "경기>경부1권>과천시",
         "경기>서해안권>부천시", "경기>서해안권>부천시>원미구", "경기>서해안권>화성시", "경기>서해안권>화성시>동탄구", "인천>미추홀구", "인천>영종구",
         "인천>제물포구", "인천>서해구", "인천>검단구", "세종", "전남광주", "전남광주>광주", "전남광주>광주>광산구", "전남광주>전남>목포시", "제주>서귀포시"]
WEEKS = [("2025%02d" % i, "2025-%02d-%02d" % (1 + (i - 1) // 4, 1 + (i - 1) % 4 * 7)) for i in range(1, 13)]
LATE = {"인천>제물포구", "인천>영종구"}           # 2025-07 이후 새로 생긴 곳처럼 뒤 주에만 값
calls = []
UPTO = [12]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        calls.append(q)
        if q.get("KEY") != "k":
            body = {"RESULT": {"CODE": "ERROR-290", "MESSAGE": "인증키가 유효하지 않습니다."}}
        elif "SttsApiTblItm" in self.path:
            its = [{"ITM_TAG": "분류", "ITM_ID": 50001 + i, "ITM_FULLNM": n} for i, n in enumerate(NAMES)] + [{"ITM_TAG": "항목", "ITM_ID": 10001, "ITM_FULLNM": "지수"}]
            p, s = int(q["pIndex"]), int(q["pSize"])
            body = {"SttsApiTblItm": [{"head": [{"list_total_count": len(its)}, {"RESULT": {"CODE": "INFO-000"}}]}, {"row": its[(p - 1) * s:p * s]}]}
        else:
            weeks = [w for w in WEEKS if w[0] >= q["START_WRTTIME"] and w[0] <= WEEKS[UPTO[0] - 1][0]]
            rows = []
            if q.get("CLS_ID") == "50125":                  # 옛 인천 중구: 1~9주, 9주는 새 구와 겹침
                for w, d in weeks:
                    if w <= "202509":
                        rows.append({"WRTTIME_IDTFR_ID": w, "WRTTIME_DESC": d, "CLS_ID": 50125, "CLS_FULLNM": None, "ITM_NM": "지수", "DTA_VAL": 90 + int(w[-2:])})
                weeks = []
            elif q.get("CLS_ID"):
                weeks = []
            for wi, (w, d) in enumerate(weeks):
                for ni, n in enumerate(NAMES):
                    if n in LATE and w < "202509":
                        continue
                    base = 100 + ni + (1 if q["STATBL_ID"].startswith("T247") else 0)
                    rows.append({"WRTTIME_IDTFR_ID": w, "WRTTIME_DESC": d, "CLS_ID": 50001 + ni, "CLS_FULLNM": None if ni % 3 == 0 else n, "CLS_NM": n.split(">")[-1], "ITM_NM": "지수",
                                 "DTA_VAL": base + int(w[-2:]) * 0.0123})
            p, s = int(q["pIndex"]), int(q["pSize"])
            page = rows[(p - 1) * s:p * s]
            body = {"SttsApiTblData": [{"head": [{"list_total_count": len(rows)}, {"RESULT": {"CODE": "INFO-000"}}]}, {"row": page}]} if rows else {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()


def run(upto=12, **env):
    UPTO[0] = upto
    e = dict(os.environ, RONE_API_URL="http://127.0.0.1:%d/SttsApiTblData.do" % srv.server_port, RONE_DATA_DIR=tmp, RONE_API_KEY="k",
             GEO_JSON=os.path.join(HERE, "..", "geo.json"), RONE_SINCE="202501")
    e.update(env)
    return subprocess.run([sys.executable, "-I", os.path.join(HERE, "rone.py")], env=e, capture_output=True, text=True)


def load():
    return json.load(open(os.path.join(tmp, "rone.json"), encoding="utf-8"))


def series(f):
    out, x = [None] * f[0], None
    for d in f[1:]:
        if d is None:
            out.append(None)
            continue
        x = d if x is None else x + d
        out.append(x)
    return out


# 1) 키 없음 · 틀린 키
r = run(RONE_API_KEY="")
assert r.returncode != 0 and "RONE_API_KEY" in r.stdout + r.stderr, r
r = run(RONE_API_KEY="x")
assert r.returncode != 0 and "ERROR-290" in r.stdout + r.stderr, r.stdout + r.stderr

# 2) 처음 받기: 8주까지, 페이지 크기 1000 이 넘도록(22곳×8주=176행이라 1쪽) → 맞추기 확인
calls.clear()
r = run(8)
assert r.returncode == 0, r.stdout + r.stderr
d = load()
assert d["wids"] == [w for w, _ in WEEKS[:8]], d["wids"]
want = {"00": "전국", "11": "서울", "11010": "서울>강북지역>도심권>종로구", "31014": "경기>경부2권>수원시>영통구", "31110": "경기>경부1권>과천시",
        "31050": "경기>서해안권>부천시", "31240": "경기>서해안권>화성시", "23030": "인천>미추홀구",
        "23080": "인천>서해구", "29010": "세종", "29": "세종", "24": "전남광주>광주", "24050": "전남광주>광주>광산구", "36": None, "36010": "전남광주>전남>목포시",
        "39020": "제주>서귀포시"}
geo = {r["c"]: r for r in json.load(open(os.path.join(HERE, "..", "geo.json"), encoding="utf-8"))}
for c, n in want.items():
    if n is None:
        assert c not in d["sale"], c
        continue
    assert c in geo or c == "00", c
    assert c in d["sale"] and c in d["rent"], (c, n)
    s = series(d["sale"][c])
    ni = NAMES.index(n)
    last = [x for x in s if x is not None][-1]
    assert last == round((100 + ni + 8 * 0.0123) * 1000), (c, n, last)
for n in ("수도권", "경기>경부2권>수원시", "경기>서해안권>부천시>원미구", "경기>서해안권>화성시>동탄구", "인천>검단구", "전남광주"):
    assert n in d["skipped"], (n, d["skipped"])
assert "23020" not in d["sale"], "제물포구는 아직 값이 없어야 함"
assert "23010" not in d["sale"] and "31014" not in d["src"], d["src"]
assert series(d["rent"]["11"])[0] == round((100 + NAMES.index("서울") + 1 + 0.0123) * 1000)

# 3) 이어 받기: 12주까지. 최근 4주(5~8주)부터 다시 받고, 늦게 생긴 곳은 시작 주가 뒤
calls.clear()
r = run(12)
assert r.returncode == 0, r.stdout + r.stderr
assert {c.get("START_WRTTIME") for c in calls if not c.get("CLS_ID")} == {"202505", None}, calls
assert {c["CLS_ID"] for c in calls if c.get("CLS_ID")} == {"50125", "50126"}, calls   # 새 구가 생겨 옛 기록을 한 번 찾음
d = load()
assert d["wids"] == [w for w, _ in WEEKS], d["wids"]
s = series(d["sale"]["31014"])
assert len(s) == 12 and s[0] == round((100 + NAMES.index("경기>경부2권>수원시>영통구") + 0.0123) * 1000), s
assert d["sale"]["23020"][0] == 8, d["sale"]["23020"][:3]     # 202509 = 9번째 주(번호 8)
assert len(series(d["sale"]["23020"])) == 12
# 영종구(23010): 9주부터 새 값, 1~8주는 옛 중구 값에 9주 비율을 맞춰 붙임
s = series(d["sale"]["23010"])
nv = round((100 + NAMES.index("인천>영종구") + 9 * 0.0123) * 1000)
assert d["sale"]["23010"][0] == 0 and s[8] == nv, (d["sale"]["23010"][:3], s[8], nv)
assert s[0] == round(91000 * nv / 99000), (s[0], round(91000 * nv / 99000))
assert d["src"]["23010"] == "인천 영종구 · 25.03 전은 옛 중구", d["src"]

# 3-1) 한 번 더 이어 받기: 이미 붙였으니 옛 기록은 다시 찾지 않는다(값도 그대로)
calls.clear()
r = run(12)
assert r.returncode == 0, r.stdout + r.stderr
assert not [c for c in calls if c.get("CLS_ID") == "50125"], calls
assert series(load()["sale"]["23010"]) == s, "옛 중구 값이 바뀌면 안 됨"
assert load()["src"]["23010"] == "인천 영종구 · 25.03 전은 옛 중구", load()["src"]
# 4) 다시 처음부터
r = run(RONE_FULL="1")
assert r.returncode == 0 and load()["wids"][0] == "202501"
print("부동산원 시험 통과 · 맞춘 지역", len(d["sale"]), "· 뺀 지역", len(d["skipped"]))
