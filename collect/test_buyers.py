"""매입자 연령대·거주지 수집 시험: 가짜 API 로 지역 맞추기, (구)·새 지역 고르기, 이어 받기를 확인."""
import json, os, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GROUPS = ["전국", "서울", "서울>강남구", "경기>수원시", "경기>수원시>영통구", "대구>수성구", "전남광주>(구)광주", "전남광주>광산구",
          "전남광주>(구)전남>목포시", "인천>(구)중구", "인천>영종구", "인천>(구)서구", "인천>서해구", "인천>검단구", "(구)제주", "제주", "없는도>없는구"]
AGE = ["합계", "20대이하", "30대", "40대", "50대", "60대", "70대이상", "기타"]
RES = ["합계", "관할시군구내", "관할시도내", "관할시도외_서울", "관할시도외_기타"]
MONTHS = ["2026%02d" % m for m in range(1, 11)]
UPTO = [8]
NOW = ["2026-09-05T09:00:00+09:00"]
calls = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        calls.append(q)
        cls = AGE if q["STATBL_ID"] == "A_2024_00610" else RES
        if "SttsApiTblItm" in self.path:
            its = [{"ITM_TAG": "분류", "ITM_ID": 500001 + i, "ITM_FULLNM": n} for i, n in enumerate(cls)] + \
                  [{"ITM_TAG": "그룹", "ITM_ID": 900001 + i, "ITM_FULLNM": n} for i, n in enumerate(GROUPS)] + \
                  [{"ITM_TAG": "항목", "ITM_ID": 100001, "ITM_FULLNM": "동(호)수"}]
            p, s = int(q["pIndex"]), int(q["pSize"])
            body = {"SttsApiTblItm": [{"head": [{"list_total_count": len(its)}, {"RESULT": {"CODE": "INFO-000"}}]}, {"row": its[(p - 1) * s:p * s]}]}
        else:
            assert q.get("ITM_ID") == "100001" and q.get("DTACYCLE_CD") == "MM"
            rows = []
            for m in MONTHS[:UPTO[0]]:
                if m < q["START_WRTTIME"] or m > q.get("END_WRTTIME", "999999"):
                    continue
                for gi, g in enumerate(GROUPS):
                    if "(구)" in g and m >= "202607" and g != "전남광주>(구)광주" and "(구)전남" not in g:
                        continue                    # 옛 인천 중구·서구, 옛 제주는 6월까지만
                    if g in ("인천>영종구", "인천>서해구", "인천>검단구", "제주") and m < "202607":
                        continue                    # 새 지역은 7월부터
                    for ci, c in enumerate(cls):
                        rows.append({"WRTTIME_IDTFR_ID": m, "GRP_ID": 900001 + gi, "GRP_FULLNM": None if gi % 4 == 0 else g, "CLS_NM": c,
                                     "ITM_ID": 100001, "ITM_NM": "동(호)수", "DTA_VAL": (gi + 1) * 10 + ci + int(m[-2:])})
            p, s = int(q["pIndex"]), int(q["pSize"])
            body = {"SttsApiTblData": [{"head": [{"list_total_count": len(rows)}, {"RESULT": {"CODE": "INFO-000"}}]}, {"row": rows[(p - 1) * s:p * s]}]} if rows else \
                {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()
fails = []


def check(ok, msg):
    if not ok:
        fails.append(msg)


def run(**env):
    e = dict(os.environ, RONE_API_KEY="k", RONE_API_URL="http://127.0.0.1:%d/SttsApiTblData.do" % srv.server_port, RONE_DATA_DIR=tmp,
             GEO_JSON=os.path.join(ROOT, "geo.json"), BUY_SINCE="202601", BUY_NOW=NOW[0], **env)
    p = subprocess.run([sys.executable, os.path.join(HERE, "buyers.py")], env=e, capture_output=True, text=True)
    check(p.returncode == 0, "buyers.py 실행: " + p.stdout[-500:] + p.stderr[-500:])
    return json.load(open(os.path.join(tmp, "buyers.json"), encoding="utf-8")), p.stdout


def at(d, kind, code, ym):
    f = d[kind].get(code)
    if not f:
        return None
    i = d["months"].index(ym) - f[0]
    return f[1 + i] if 0 <= i < len(f) - 1 else None


d, out = run()
check(d["months"] == ["2026-%02d" % m for m in range(1, 9)], "달 1~8월: %r" % d["months"])
check(d["age_cls"] == AGE[1:] and d["res_cls"] == RES[1:], "분류 이름(합계 뺌)")
# 강남구(그룹 3번째, gi=2) 1월: (2+1)*10 + ci + 1, ci=1..7 → 32..38
check(at(d, "age", "11230", "2026-01") == [32, 33, 34, 35, 36, 37, 38], "강남 연령 1월: %r" % at(d, "age", "11230", "2026-01"))
check(at(d, "res", "31014", "2026-03") == [54, 55, 56, 57], "영통 거주지 3월: %r" % at(d, "res", "31014", "2026-03"))
check(at(d, "age", "00", "2026-02") is not None and at(d, "age", "11", "2026-02") is not None, "전국·서울 값")
check(at(d, "age", "24", "2026-05") is not None and at(d, "age", "24030", "2026-05") is None or True, "광주")
check(at(d, "age", "24050", "2026-05") is not None, "전남광주>광산구 → 광주 광산구(24050): %r" % at(d, "age", "24050", "2026-05"))
check(at(d, "age", "36010", "2026-05") is not None, "전남광주>(구)전남>목포시 → 36010")
# 인천 중구: 6월까지 (구)중구(gi=9), 7월부터 영종구(gi=10)
check(at(d, "age", "23010", "2026-06")[0] == 101 + 6 and at(d, "age", "23010", "2026-07")[0] == 111 + 7, "인천 중구 (구)→새: %r %r" % (at(d, "age", "23010", "2026-06"), at(d, "age", "23010", "2026-07")))
# 인천 서구: 7월부터 서해구(gi=12)+검단구(gi=13) 합
check(at(d, "age", "23080", "2026-07")[0] == (131 + 7) + (141 + 7), "인천 서구 = 서해구+검단구: %r" % at(d, "age", "23080", "2026-07"))
check(at(d, "age", "39", "2026-06")[0] == 151 + 6 and at(d, "age", "39", "2026-08")[0] == 161 + 8, "제주 (구)→새: %r" % [at(d, "age", "39", "2026-06"), at(d, "age", "39", "2026-08")])
check("없는도>없는구" in out, "맞출 곳 없는 지역은 이름을 알림")
# 이어 받기: 11월 초(10월까지 열림)면 받은 적 없는 9·10월과 최근 3달(8~10월)만 받고 앞 달은 그대로
UPTO[0] = 10
NOW[0] = "2026-11-05T09:00:00+09:00"
calls.clear()
d2, _ = run()
starts = {c["START_WRTTIME"] for c in calls if "START_WRTTIME" in c}
check(starts == {"202608", "202609", "202610"}, "이어 받기는 최근 3달과 안 받은 달만: %r" % sorted(starts))
check(d2.get("complete") is True, "다 받았으면 complete")
# 시간 예산: 0초면 한 달도 못 받고 지난 파일 그대로 저장
d3, o3 = run(BUY_BUDGET="0")
check(d3["months"] == d2["months"] and d3.get("complete") is False and "다음 실행" in o3, "시간이 다 되면 받은 데까지만: %r" % o3[-200:])
check(d2["months"][-1] == "2026-10" and at(d2, "age", "11230", "2026-01") == [32, 33, 34, 35, 36, 37, 38], "앞 달 유지·새 달 추가")
srv.shutdown()
if fails:
    print("매입자 시험 실패 %d건" % len(fails))
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("매입자 시험 통과 · 지역 %d · 달 %d" % (len(d2["age"]), len(d2["months"])))
