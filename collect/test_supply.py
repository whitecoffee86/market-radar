"""공급 파이프라인 수집 시험: 가짜 청약홈·부동산원·인구 API 로 입주 예정 합치기, 인허가 누계 풀기, 인구 맞추기, 기한 확인."""
import json, os, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
calls = []
POP_OK = [False]
OLD = [  # 청약홈 과거 공고(2020~2023)
    {"HOUSE_MANAGE_NO": "2021000001", "PBLANC_NO": "2021000001", "HOUSE_NM": "영통 예시 아파트", "SUBSCRPT_AREA_CODE_NM": "경기",
     "HSSPLY_ADRES": "경기도 수원시 영통구 원천동 1", "TOT_SUPLY_HSHLDCO": "500", "RCRIT_PBLANC_DE": "2021-05-01",
     "MVN_PREARNGE_YM": "202406", "HOUSE_DTL_SECD_NM": "민영", "CNSTRCT_ENTRPS_NM": "지에스건설 주식회사"},
    {"HOUSE_MANAGE_NO": "2022000002", "PBLANC_NO": "2022000099", "HOUSE_NM": "강남 공공", "SUBSCRPT_AREA_CODE_NM": "서울",
     "HSSPLY_ADRES": "서울특별시 강남구 수서동 1", "TOT_SUPLY_HSHLDCO": "300", "RCRIT_PBLANC_DE": "2022-03-01",
     "MVN_PREARNGE_YM": "202512", "HOUSE_DTL_SECD_NM": "국민", "CNSTRCT_ENTRPS_NM": "어느건설"},
    {"HOUSE_MANAGE_NO": "2023000003", "PBLANC_NO": "2023000003", "HOUSE_NM": "어느 아파트(잔여세대)", "SUBSCRPT_AREA_CODE_NM": "서울",
     "HSSPLY_ADRES": "서울특별시 종로구 1", "TOT_SUPLY_HSHLDCO": "10", "RCRIT_PBLANC_DE": "2023-03-01",
     "MVN_PREARNGE_YM": "202601", "HOUSE_DTL_SECD_NM": "민영", "CNSTRCT_ENTRPS_NM": "어느건설"},
    {"HOUSE_MANAGE_NO": "2024000010", "PBLANC_NO": "2024000010", "HOUSE_NM": "겹치는 단지", "SUBSCRPT_AREA_CODE_NM": "서울",
     "HSSPLY_ADRES": "서울특별시 종로구 2", "TOT_SUPLY_HSHLDCO": "99", "RCRIT_PBLANC_DE": "2023-12-30",
     "MVN_PREARNGE_YM": "202701", "HOUSE_DTL_SECD_NM": "민영", "CNSTRCT_ENTRPS_NM": "어느건설"},
]
# 부동산원 표
CLS = {
    "T235263129553687": ["전국>아파트", "전국>합계(가구수기준)", "서울>아파트", "수도권>아파트", "경기>아파트"],
    "T233033129823134": ["전국>총계", "서울>총계", "서울>공공부문>소계", "경기>총계"],
    "T244633134461863": ["전국", "수도권", "수도권>서울", "수도권>경기", "5대광역시 및 세종특별자치시>세종"],
    "T237273130004614": ["전국>총계", "서울>총계", "경기>총계"],
}
MONTHS = ["2025%02d" % m for m in range(1, 13)] + ["2026%02d" % m for m in range(1, 11)]


def val(sid, ci, m):
    if sid == "T235263129553687":       # 누계: 그 해 1월부터 달마다 (ci+1)*10 씩 늘어난다
        return (ci + 1) * 10 * int(m[4:])
    return (ci + 1) * 100 + int(m[4:])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, code=200):
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        calls.append((u.path, q))
        if u.path.startswith("/rone/"):
            sid = q["STATBL_ID"]
            cl = CLS[sid]
            if "SttsApiTblItm" in u.path:
                its = [{"ITM_TAG": "분류", "ITM_ID": 50001 + i, "ITM_FULLNM": n} for i, n in enumerate(cl)] + \
                      [{"ITM_TAG": "항목", "ITM_ID": 10001, "ITM_FULLNM": "실적"}]
                return self.send({"SttsApiTblItm": [{"head": [{"list_total_count": len(its)}]}, {"row": its}]})
            ci = int(q["CLS_ID"]) - 50001
            rows = [{"WRTTIME_IDTFR_ID": m, "CLS_ID": 50001 + ci, "DTA_VAL": val(sid, ci, m)} for m in MONTHS
                    if m >= q["START_WRTTIME"] and not (sid == "T237273130004614" and m > "202609")]
            return self.send({"SttsApiTblData": [{"head": [{"list_total_count": len(rows)}]}, {"row": rows}]})
        if "getAPTLttotPblancDetail" in u.path:
            assert q["cond[RCRIT_PBLANC_DE::LT]"] == "2024-01-01" and q["cond[RCRIT_PBLANC_DE::GTE]"] == "2020-01-01"
            return self.send({"data": OLD, "matchCount": len(OLD)})
        if u.path.startswith("/pop"):
            if not POP_OK[0]:
                return self.send({"OpenAPI_ServiceResponse": {"cmmMsgHeader": {"errMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"}}}, 403)
            assert q["lv"] == ("1" if q["stdgCd"] == "3600000000" else "2")
            rows = {"3600000000": [{"ctpvNm": "세종특별자치시", "sggNm": "", "totNmprCnt": "390000"}],
                    "1200000000": [{"ctpvNm": "전남광주통합특별시", "sggNm": "광산구", "totNmprCnt": "390000"},
                                   {"ctpvNm": "전남광주통합특별시", "sggNm": "목포시", "totNmprCnt": "210000"}],
                    "1100000000": [{"ctpvNm": "서울특별시", "sggNm": "강남구", "totNmprCnt": "550,000", "hhCnt": "230000"},
                                   {"ctpvNm": "서울특별시", "sggNm": "종로구", "totNmprCnt": "140000", "hhCnt": "70000"}],
                    "4100000000": [{"ctpvNm": "경기도", "sggNm": "수원시", "totNmprCnt": "1190000"},
                                   {"ctpvNm": "경기도", "sggNm": "수원시 영통구", "totNmprCnt": "370000"},
                                   {"ctpvNm": "경기도", "sggNm": "수원시 장안구", "totNmprCnt": "270000"},
                                   {"ctpvNm": "경기도", "sggNm": "부천시", "totNmprCnt": "780000"},
                                   {"ctpvNm": "경기도", "sggNm": "부천시 원미구", "totNmprCnt": "400000"},
                                   {"ctpvNm": "경기도", "sggNm": "부천시 소사구", "totNmprCnt": "380000"}]}.get(q["stdgCd"], [])
            return self.send({"Response": {"head": {"resultCode": "0"}, "items": {"item": rows}}})
        self.send({}, 404)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
tmp = tempfile.mkdtemp()
fails = []


def check(c, msg):
    if not c:
        fails.append(msg)


full = {"since": "2024-01-01", "apt": [
    {"id": "2024000010", "pbl": "2024000010", "name": "겹치는 단지", "geo": "11010", "units": 120, "movein": "202701", "kind": "민영", "top10": ["GS건설"]},
    {"id": "2025000020", "pbl": "2025000020", "name": "잔여 공고", "minor": True, "geo": "11010", "units": 5, "movein": "202702", "kind": "민영", "top10": []},
    {"id": "2025000030", "pbl": "2025000030", "name": "입주월 없음", "geo": "11010", "units": 50, "movein": "", "kind": "민영", "top10": []},
    {"id": "2026000040", "pbl": "2026000040", "name": "새 단지", "geo": "31014", "units": 800, "movein": "202812", "kind": "민영", "top10": []},
]}
json.dump(full, open(os.path.join(tmp, "cheongyak_full.json"), "w"), ensure_ascii=False)
env = dict(os.environ, SUPPLY_DATA_DIR=tmp, SUPPLY_RONE_URL=f"http://127.0.0.1:{port}/rone/SttsApiTblData.do",
           SUPPLY_POP_URL=f"http://127.0.0.1:{port}/pop", CY_API_BASE=f"http://127.0.0.1:{port}/cy", CY_PER_PAGE="100",
           GEO_JSON=os.path.join(ROOT, "geo.json"), DATA_GO_KR_KEY="k", RONE_API_KEY="r", SUPPLY_NOW="2026-12-19T09:00:00+09:00",
           NO_PROXY="127.0.0.1")


def run():
    r = subprocess.run([sys.executable, os.path.join(HERE, "supply.py")], env=env, capture_output=True, text=True, timeout=120)
    if r.returncode:
        print(r.stdout, r.stderr)
        raise SystemExit("supply.py 실패")
    return json.load(open(os.path.join(tmp, "supply.json"), encoding="utf-8")), r.stdout


d, out = run()
mv = {r[0]: r for r in d["mv"]}
check(set(mv) == {"2021000001", "2022000002", "2024000010", "2026000040"}, f"입주 단지 고르기 {sorted(mv)}")
check(mv["2024000010"][3] == 120 and mv["2024000010"][6] == "GS건설", "겹치는 단지는 새 파일 값을 쓴다")
check(mv["2021000001"][2] == "31014" and mv["2022000002"][2] == "11230", f"과거 공고 시군구 {mv['2021000001'][2]} {mv['2022000002'][2]}")
check(mv["2022000002"][5] == 1 and mv["2022000002"][-1] == "2022000099", "국민·공고번호 다를 때만 붙임")
check(len(mv["2021000001"]) == 7, "공고번호가 같으면 붙이지 않음")
check([r[4] for r in d["mv"]] == sorted(r[4] for r in d["mv"]), "입주월 순서")
p = d["pipe"]
check(p["months"][0] == "201501" and p["months"][-1] == "202610", f"달 범위 {p['months'][0]} {p['months'][-1]}")
i25, i26 = p["months"].index("202501"), p["months"].index("202601")
pm = p["s"]["permit"]
check(set(pm) == {"00", "11", "31"}, f"인허가 시도 {sorted(pm)}")
check(pm["11"][i25] == 30 and pm["11"][i25 + 1] == 30 and pm["11"][i26] == 30, f"누계 풀기 {pm['11'][i25:i25 + 3]}")
check(pm["00"][i25 - 1] is None, "자료 없는 달은 null")
check(set(p["s"]["start"]) == {"00", "11", "31"} and p["s"]["start"]["11"][i25] == 201, "착공 총계만")
check(set(p["s"]["sale"]) == {"00", "11", "31", "29"}, f"분양 시도 {sorted(p['s']['sale'])}")
check(p["asof"]["done"] == "202609" and p["s"]["done"]["00"][-1] is None, "준공 마지막 달")
check(d["pop"] is None and "활용신청" in out, "인구 미신청이면 건너뜀")
n_rone = sum(1 for c in calls if c[0].startswith("/rone/"))
old_calls = sum(1 for c in calls if "getAPTLttotPblancDetail" in c[0])

POP_OK[0] = True
d2, out2 = run()
check(sum(1 for c in calls if c[0].startswith("/rone/")) == n_rone, "7일 안에는 부동산원을 다시 부르지 않음")
check(sum(1 for c in calls if "getAPTLttotPblancDetail" in c[0]) == old_calls, "30일 안에는 과거 공고를 다시 받지 않음")
pop = (d2.get("pop") or {}).get("pop") or {}
check(pop.get("11230") == 550000 and pop.get("31014") == 370000 and pop.get("31011") == 270000, f"인구 {pop}")
check(pop.get("31050") == 780000, f"구가 따로 있는 시는 합계 줄을 빼고 구를 더함 {pop.get('31050')}")
check(d2["pop"]["ym"] == "202610", f"인구 기준 달 {d2['pop']['ym']}")
check(pop.get("29010") == 390000, f"세종은 시도 합계 {pop.get('29010')}")
check(pop.get("24050") == 390000 and pop.get("36010") == 210000, f"광주·전남은 통합특별시 한 번에 {pop.get('24050')} {pop.get('36010')}")
check(sum(1 for c in calls if c[1].get("stdgCd") == "1200000000") == 1, "통합특별시는 한 번만 부름")
check(len(d2["mv"]) == 4 and d2["pipe"]["months"] == p["months"], "다시 돌려도 같은 결과")

if fails:
    print("공급 시험 실패:\n - " + "\n - ".join(fails))
    sys.exit(1)
print(f"공급 시험 통과 · 입주 단지 {len(d['mv'])} · 시도 {len(pm)} · 인구 {len(pop)}")
