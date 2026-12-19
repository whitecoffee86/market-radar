"""부동산원 R-ONE: 매입자 연령대·거주지별 아파트 매매거래 통계표 모양 확인."""
import json, os, time, urllib.parse, urllib.request
from collections import Counter
KEY = os.environ.get("RONE_API_KEY", "").strip()
BASE = "https://www.reb.or.kr/r-one/openapi/"
def get(api, **q):
    q = {"KEY": KEY, "Type": "json", **q}
    for w in (0, 3, 8):
        time.sleep(w)
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + api + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace"))
        except Exception as e:
            err = type(e).__name__
    print("실패", api, err); return {}
def rows(d):
    for k, v in d.items():
        if isinstance(v, list) and len(v) > 1 and isinstance(v[1], dict) and "row" in v[1]:
            return v[1]["row"], v[0].get("head", [{}])[0].get("list_total_count")
    return [], 0
for sid in ("A_2024_00610", "A_2024_00609"):
    it, n = rows(get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000))
    print("\n==", sid, "항목", n, Counter(x["ITM_TAG"] for x in it))
    for x in it:
        if x["ITM_TAG"] != "그룹": print("   ", x["ITM_TAG"], x["ITM_ID"], x["ITM_FULLNM"])
    g = [x["ITM_FULLNM"] for x in it if x["ITM_TAG"] == "그룹"]
    print("   그룹 예", g[:5], "…", [x for x in g if "(구)" in x or "광주" in x or "제주" in x or "세종" in x or "인천" in x][:40])
    d, n = rows(get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD="MM", START_WRTTIME="202609", END_WRTTIME="202612", pSize=1000))
    print("   자료 총", n, "달", sorted(Counter(x["WRTTIME_IDTFR_ID"] for x in d).items()))
    print("   ITM", Counter((x["ITM_ID"], x["ITM_NM"]) for x in d))
    for x in d:
        if (x.get("GRP_FULLNM") or "") in ("전국", "서울>강남구", "대구>수성구", "경기>수원시>영통구", "경기>수원시 영통구") and x["WRTTIME_IDTFR_ID"] >= "202610":
            print("    ", x["WRTTIME_IDTFR_ID"], x["GRP_FULLNM"], x["CLS_NM"], x["ITM_NM"], x["DTA_VAL"])
    print("   경기 예", sorted({x["GRP_FULLNM"] for x in d if (x.get("GRP_FULLNM") or "").startswith("경기>수원")}))
    t0 = time.time(); d2, n2 = rows(get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD="MM", START_WRTTIME="202401", END_WRTTIME="202401", pSize=1000)); print("   한 달 행수", n2, round(time.time() - t0, 1), "초")
