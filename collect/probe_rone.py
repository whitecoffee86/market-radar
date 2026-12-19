"""확인용: 공급 파이프라인 — 부동산원 인허가·착공·준공·신규분양 표 모양, 청약홈 과거 공고 수, 주민등록 인구 API."""
import json, os, time, urllib.parse, urllib.request
from collections import Counter
KEY = os.environ.get("RONE_API_KEY", "").strip()
BASE = "https://www.reb.or.kr/r-one/openapi/"
def get(api, **q):
    q = {"KEY": KEY, "Type": "json", **q}
    err = ""
    for w in (0, 3, 8):
        time.sleep(w)
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + api + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace"))
        except Exception as e:
            err = type(e).__name__
    print("실패", api, q.get("STATBL_ID"), err); return {}
def rows(d):
    for k, v in d.items():
        if isinstance(v, list) and len(v) > 1 and isinstance(v[1], dict) and "row" in v[1]:
            return v[1]["row"], v[0].get("head", [{}])[0].get("list_total_count")
    return [], 0
T = {"인허가": "T235263129553687", "착공": "T233033129823134", "준공": "T237273130004614", "분양": "T244633134461863"}
for nm, sid in T.items():
    it, n = rows(get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000))
    cls = [x for x in it if x.get("ITM_TAG") != "항목"]
    pick = [x for x in cls if (x.get("ITM_FULLNM") or "").count(">") <= 1 and any(k in (x.get("ITM_FULLNM") or "") for k in ("총계", "아파트", "합계(가구", ">계"))] or cls[:20]
    print("\n==", nm, sid, "분류", len(cls), "| 고른 분류", len(pick))
    print("  ", [(x["ITM_ID"], x["ITM_FULLNM"]) for x in pick][:60])
    if nm == "인허가":
        print("   인허가 서울 전체", [x["ITM_FULLNM"] for x in cls if (x.get("ITM_FULLNM") or "").startswith("서울")][:40])
    c0 = pick[0]
    t0 = time.time()
    d, n = rows(get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD="MM", CLS_ID=c0["ITM_ID"], START_WRTTIME="201501", pSize=1000))
    tp = sorted(Counter(x["WRTTIME_IDTFR_ID"] for x in d))
    print("   CLS_ID 거르기", c0["ITM_FULLNM"], "행", n, len(d), "다른 분류 섞임", len({x["CLS_ID"] for x in d}), "시점", tp[:2], "…", tp[-3:], round(time.time() - t0, 1), "초")
    print("   예", [(x["WRTTIME_IDTFR_ID"], x["ITM_NM"], x["DTA_VAL"]) for x in d if x["WRTTIME_IDTFR_ID"][:4] in ("2025", "2026")][:16])
# 청약홈 과거 공고 수
DK = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if "%" in DK: DK = urllib.parse.unquote(DK)
def cy(cond):
    q = {"page": 1, "perPage": 2, "returnType": "JSON", "serviceKey": DK, **cond}
    try:
        b = json.loads(urllib.request.urlopen("https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail?" + urllib.parse.urlencode(q), timeout=40).read())
        return b.get("matchCount"), [(x.get("RCRIT_PBLANC_DE"), x.get("MVN_PREARNGE_YM"), x.get("TOT_SUPLY_HSHLDCO")) for x in b.get("data") or []]
    except Exception as e:
        return type(e).__name__, []
print("\n== 청약홈 연도별 공고 수")
for y in range(2017, 2025):
    print("  ", y, cy({"cond[RCRIT_PBLANC_DE::GTE]": f"{y}-01-01", "cond[RCRIT_PBLANC_DE::LT]": f"{y+1}-01-01"}))
# 주민등록 인구(행정안전부) — 활용신청 여부 확인
print("\n== 주민등록 인구 API")
for lv, cd in ((1, "1000000000"), (2, "1100000000"), (2, "4100000000")):
    q = {"serviceKey": DK, "stdgCd": cd, "srchFrYm": "202610", "srchToYm": "202610", "lv": lv, "regSeCd": 1, "type": "JSON", "numOfRows": 100, "pageNo": 1}
    try:
        r = urllib.request.urlopen("https://apis.data.go.kr/1741000/stdgPpltnHhStus/selectStdgPpltnHhStus?" + urllib.parse.urlencode(q), timeout=30)
        s = r.read().decode("utf-8", "replace")
        print("  lv", lv, cd, r.status, s[:600])
    except urllib.error.HTTPError as e:
        print("  lv", lv, cd, "HTTP", e.code, e.read()[:300])
    except Exception as e:
        print("  lv", lv, cd, type(e).__name__)
