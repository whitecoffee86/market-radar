"""미분양 수집 시험: 가짜 API 로 지역 맞추기, 인천 개편 전후 전환, 광주·전남 합계, 시 전체 값, 이어 받기."""
import json, os, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ["전국>계", "서울>계", "서울>강남구", "경기>계", "경기>수원시", "경기>부천시", "경기>화성시", "경기>여주군", "인천>계", "인천>(구)중구",
         "인천>(구)서구", "인천>(구)동구", "인천>영종구", "인천>제물포구", "인천>서해구", "인천>검단구", "전남광주>계", "전남광주>(구)광주", "전남광주>동구", "전남광주>광산구",
         "전남광주>(구)전남", "전남광주>목포시", "대구>군위군", "세종>계", "세종>세종시"]
MONTHS = ["2026%02d" % i for i in range(1, 11)]
OLD_ONLY = {"인천>(구)중구", "인천>(구)서구", "인천>(구)동구", "전남광주>(구)광주", "전남광주>(구)전남"}       # 6월까지
NEW_ONLY = {"인천>영종구", "인천>제물포구", "인천>서해구", "인천>검단구"}                                    # 7월부터
UPTO, calls = [10], []


def value(n, m):
    return (NAMES.index(n) + 1) * 10 + int(m[-2:])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        calls.append(q)
        p, s = int(q["pIndex"]), int(q["pSize"])
        if "SttsApiTblItm" in self.path:
            its = [{"ITM_TAG": "분류", "ITM_ID": 50001 + i, "ITM_FULLNM": n} for i, n in enumerate(NAMES)]
            body = {"SttsApiTblItm": [{"head": [{"list_total_count": len(its)}]}, {"row": its[(p - 1) * s:p * s]}]}
        else:
            rows = []
            for m in MONTHS[:UPTO[0]]:
                if m < q["START_WRTTIME"]:
                    continue
                for i, n in enumerate(NAMES):
                    if (n in OLD_ONLY and m >= "202607") or (n in NEW_ONLY and m < "202607"):
                        continue
                    rows.append({"WRTTIME_IDTFR_ID": m, "CLS_ID": 50001 + i, "CLS_FULLNM": None, "ITM_NM": "미분양현황", "DTA_VAL": value(n, m)})
            body = {"SttsApiTblData": [{"head": [{"list_total_count": len(rows)}]}, {"row": rows[(p - 1) * s:p * s]}]}
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()


def run(upto):
    UPTO[0] = upto
    e = dict(os.environ, RONE_API_URL="http://127.0.0.1:%d/SttsApiTblData.do" % srv.server_port, RONE_DATA_DIR=tmp, RONE_API_KEY="k",
             GEO_JSON=os.path.join(HERE, "..", "geo.json"), UNSOLD_SINCE="202601")
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "unsold.py")], env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.load(open(os.path.join(tmp, "unsold.json"), encoding="utf-8"))


d = run(8)
M = d["months"]
assert M == MONTHS[:8], M
at = lambda c, m: d["v"][c][M.index(m)]
assert at("00", "202603") == value("전국>계", "202603")      # 원자료에 있으면 그대로
assert at("11230", "202605") == value("서울>강남구", "202605")                      # 강남구(2018 코드 11230)
assert "23010" not in d["v"] and d["cof"]["23010"] == d["cof"]["23020"] == "중구·동구@23", d["cof"]
jd = d["city"]["중구·동구@23"]
assert jd[M.index("202606")] == value("인천>(구)중구", "202606") + value("인천>(구)동구", "202606")
assert jd[M.index("202607")] == value("인천>영종구", "202607") + value("인천>제물포구", "202607")
assert at("23080", "202606") == value("인천>(구)서구", "202606")
assert at("23080", "202608") == value("인천>서해구", "202608") + value("인천>검단구", "202608")
assert at("24", "202606") == value("전남광주>(구)광주", "202606")
assert at("24", "202607") == value("전남광주>동구", "202607") + value("전남광주>광산구", "202607")
assert at("36", "202606") == value("전남광주>(구)전남", "202606") and at("36", "202607") == value("전남광주>목포시", "202607")
assert at("36010", "202602") == value("전남광주>목포시", "202602")
assert at("37310", "202601") == value("대구>군위군", "202601") and at("29010", "202601") == value("세종>세종시", "202601") and at("29", "202601") == value("세종>계", "202601")
assert at("31050", "202601") == value("경기>부천시", "202601") and at("31240", "202601") == value("경기>화성시", "202601")
assert d["cof"]["31014"] == "수원시@31" and d["city"]["수원시@31"][0] == value("경기>수원시", "202601"), (d["cof"], list(d["city"]))
assert "경기>여주군" in d["skipped"] and "전남광주>계" in d["skipped"], d["skipped"]
# 이어 받기: 최근 석 달(6~8월)부터
calls.clear()
d = run(10)
assert {c.get("START_WRTTIME") for c in calls if "DTACYCLE_CD" in c} == {"202606"}, calls
assert d["months"] == MONTHS and d["v"]["24"][9] == value("전남광주>동구", "202610") + value("전남광주>광산구", "202610")
assert d["city"]["중구·동구@23"][0] == value("인천>(구)중구", "202601") + value("인천>(구)동구", "202601"), "지난 값 유지"
print("미분양 시험 통과 · 지역", len(d["v"]), "· 시 전체", len(d["city"]))
